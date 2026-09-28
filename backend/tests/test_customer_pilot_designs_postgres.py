"""Preview generation and delivery lifecycle against disposable PostgreSQL only."""
import base64
from io import BytesIO
from uuid import UUID

from PIL import Image
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from tests.test_customer_pilot_postgres import pilot, proposal, _ISOLATED
from app.core.database import async_session_maker
from app.models.customer_pilot import PilotDesignJob as Job, PilotSession as Session, PilotRun as Run
from app.services import customer_pilot as live, customer_pilot_designs as designs, customer_pilot_media as media

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable pilot database required")]
REQUEST = {"brief": "A mountain line design with initials CC and clear chip space", "finish_id": "CC-BLANK-01"}


def png():
    out = BytesIO()
    Image.new("RGB", (512, 640), "white").save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode()


async def queued(pilot):
    pilot.cfg["design_generation_enabled"] = True
    cid = await pilot.conversation()
    await pilot.incoming(cid, "Please make a mountain design")
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(design_request=REQUEST)))["status"] == "sent"
    async with async_session_maker() as db:
        claimed = await designs.claim(db)
    assert claimed["brief"] == REQUEST["brief"]
    return cid, claimed


async def test_preview_survives_new_question_then_delivers_once(pilot, monkeypatch, tmp_path):
    monkeypatch.setattr(designs, "UPLOADS", tmp_path)
    monkeypatch.setattr(media, "UPLOADS", tmp_path)
    cid, job = await queued(pilot)
    await pilot.incoming(cid, "Will it work in an ATM?")
    async with async_session_maker() as db:
        assert (await designs.complete(db, UUID(job["id"]), job["lease_token"], png()))["status"] == "ready"
        await designs.claim(db)
    assert len(pilot.uploads) == 0  # The pending customer question comes first.
    await pilot.complete(await pilot.claim())
    async with async_session_maker() as db:
        await designs.claim(db)
        await designs.claim(db)
        await designs.claim(db)
        saved = await db.get(Job, UUID(job["id"]), populate_existing=True)
        assert saved.status == "sent"
    assert len(pilot.uploads) == 1
    images = [s for s in pilot.sent if s["type"] == "image"]
    assert len(images) == 1
    assert images[0]["image"]["id"] == "synthetic-media-id"
    assert "concept" in images[0]["image"]["caption"]
    assert all(s["to"] == pilot.cfg["recipient"] for s in pilot.sent)
    assert all(not any(k.startswith("_") for k in s) for s in pilot.sent)


@pytest.mark.parametrize("action", ["stop", "takeover", "reset", "disable", "wrong_scope"])
async def test_preview_cannot_deliver_after_scope_change(pilot, action):
    cid, job = await queued(pilot)
    async with async_session_maker() as db:
        if action == "takeover":
            await live.human_takeover(db, cid)
            await db.commit()
        elif action == "reset":
            # Test config is a fixture, so use the same cancellation primitive.
            session = await db.scalar(select(Session).where(Session.conversation_id == cid))
            await live.cancel_pending(db, session, "founder_context_reset")
            await db.commit()
        elif action == "disable":
            pilot.cfg["design_generation_enabled"] = False
        elif action == "wrong_scope":
            pilot.cfg["recipient"] = "919000000001"
    if action == "stop":
        await pilot.incoming(cid, "stop")
    async with async_session_maker() as db:
        with pytest.raises(HTTPException) as error:
            await designs.complete(db, UUID(job["id"]), job["lease_token"], png())
        assert error.value.status_code == 409
    assert not pilot.uploads


async def test_replacement_supersedes_old_generation(pilot):
    cid, old = await queued(pilot)
    await pilot.incoming(cid, "Actually make it a lion")
    await pilot.complete(await pilot.claim(), proposal(design_request={**REQUEST, "brief": "A lion face in flat gold, preserve the chip"}))
    async with async_session_maker() as db:
        with pytest.raises(HTTPException):
            await designs.complete(db, UUID(old["id"]), old["lease_token"], png())
        new = await designs.claim(db)
        assert new["id"] != old["id"]


async def test_disabled_generation_rejects_proposal(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    await pilot.complete(job, proposal(design_request=REQUEST))
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        assert run.error == "invalid_proposal"
        assert await db.scalar(select(Job).where(Job.run_id == run.id)) is None
    assert not pilot.uploads


async def test_untrusted_image_bytes_rejected(pilot):
    _, job = await queued(pilot)
    async with async_session_maker() as db:
        with pytest.raises(HTTPException) as error:
            await designs.complete(db, UUID(job["id"]), job["lease_token"], base64.b64encode(b"<svg/>").decode())
        assert error.value.status_code == 422


async def test_sample_native_upload_and_log(pilot, monkeypatch, tmp_path):
    monkeypatch.setattr(media, "UPLOADS", tmp_path)
    asset = media.samples()[0]
    monkeypatch.setattr(live, "catalogue", lambda: [asset])
    cid = await pilot.conversation()
    await pilot.incoming(cid, "Show real AmEx samples")
    await pilot.complete(await pilot.claim(), proposal(design_ids=[asset["id"]]))
    assert len(pilot.uploads) == 1
    image = pilot.sent[-1]
    assert image["image"]["id"] == "synthetic-media-id"
    assert "real sample photo" in image["image"]["caption"]
    assert "https://metalexpress.in" in image["image"]["caption"]
