"""Token/role boundaries and code privacy, with isolated PG and fake couriers."""
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from app.api.deps import get_current_agent
from app.api.website.deps import get_website_brand
from app.api.website import forward_pickups as public
from app.api.admin import forward_pickups as admin
from app.core.database import async_session_maker
from app.core.database import get_db
from app.main import validation_exception_handler
from app.models.agent import AgentRole
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent
from app.services import shiprocket_pickup_service as flow
from tests.test_shiprocket_forward_pickup_postgres import setup, ADDRESS, ISOLATED, ready

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason="Disposable shiprocket_test DB required")]


def app_for(setup, monkeypatch):
    app = FastAPI()
    app.include_router(public.router, prefix="/api/v1")
    app.include_router(admin.router, prefix="/admin")
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    async def db():
        async with async_session_maker() as session:
            yield session
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_website_brand] = lambda: SimpleNamespace(id=setup.brand)
    monkeypatch.setattr(public, "throttle", AsyncMock())
    return app


async def token(setup):
    async with async_session_maker() as db:
        return flow.token_for(await db.get(Intent, setup.id))


async def test_get_is_read_only_and_token_and_brand_bound(setup, monkeypatch):
    app = app_for(setup, monkeypatch)
    link = await token(setup)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test.invalid") as client:
        result = await client.get("/api/v1/pickups/" + link)
        assert result.status_code == 200
        assert result.json()["state"] == "awaiting_confirmation"
        assert "no-store" in result.headers["cache-control"]
        assert result.headers["referrer-policy"] == "no-referrer"
        assert not setup.provider.calls
        assert (await client.get("/api/v1/pickups/" + link[:-1] + ("a" if link[-1] != "a" else "b"))).status_code == 404
        app.dependency_overrides[get_website_brand] = lambda: SimpleNamespace(id=uuid4())
        assert (await client.get("/api/v1/pickups/" + link)).status_code == 404
        assert not setup.provider.calls


async def test_customer_confirmation_requires_parcel_readiness(setup, monkeypatch):
    app = app_for(setup, monkeypatch)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test.invalid") as client:
        response = await client.post("/api/v1/pickups/" + await token(setup) + "/confirm", json=ADDRESS | {"ready": False})
        assert response.status_code == 422
        assert not setup.provider.calls


async def test_malformed_code_never_echoes_or_logs_input(setup, monkeypatch, caplog):
    app = app_for(setup, monkeypatch)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test.invalid") as client:
        response = await client.post("/api/v1/pickups/" + await token(setup) + "/otp/verify", json={"code": "981173-invalid"})
        assert response.status_code == 422
        assert "981173" not in response.text
        assert "981173" not in caplog.text
        assert not setup.provider.calls


async def test_real_route_otp_workflow_uses_no_local_code_storage(setup, monkeypatch):
    await ready(setup)
    app = app_for(setup, monkeypatch)
    base = "/api/v1/pickups/" + await token(setup)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test.invalid") as client:
        requested = await client.post(base + "/otp/request", json={})
        assert requested.status_code == 202 and requested.json()["can_verify_otp"]
        verified = await client.post(base + "/otp/verify", json={"code": "198173"})
        assert verified.status_code == 202 and verified.json()["state"] == "queued"
        assert "198173" not in verified.text
        assert setup.provider.calls.count("otp_verify") == 1


async def test_admin_trial_requires_admin_role(setup, monkeypatch):
    app = app_for(setup, monkeypatch)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test.invalid") as client:
        assert (await client.post("/admin/forward-pickups/trials", json={})).status_code == 401
        app.dependency_overrides[get_current_agent] = lambda: SimpleNamespace(role=AgentRole.AGENT)
        assert (await client.post("/admin/forward-pickups/trials", json={})).status_code == 403
        app.dependency_overrides[get_current_agent] = lambda: SimpleNamespace(role=AgentRole.ADMIN)
        response = await client.post("/admin/forward-pickups/trials", json={})
        assert response.status_code == 201 and response.json()["intent"]["id"] == str(setup.id)
        assert not setup.provider.calls
