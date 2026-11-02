"""
Test Configuration and Fixtures
"""

import asyncio
import os
import pytest
from typing import AsyncGenerator, Generator

import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.core.config import settings
from app.core.database import Base, engine, get_db


# Test database URL (use a separate test database)
TEST_DATABASE_URL = settings.database_url.replace('/carboncraft', '/carboncraft_test')


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(autouse=True)
def _session_loop_is_current(event_loop) -> Generator:
    """Keep the session loop installed as the thread's current loop around every test.

    A test that calls ``asyncio.run()`` (test_advance_offer does) ends with ``set_event_loop(None)``. The thread then
    has no current loop, and pytest-asyncio's ``asyncio.get_event_loop()`` fails every later async test in the same
    process with "There is no current event loop in thread 'MainThread'". That is what made one combined pytest run
    report ~1,800 false failures and forced one-process-per-file runs.
    """
    asyncio.set_event_loop(event_loop)
    yield
    asyncio.set_event_loop(event_loop)


@pytest.fixture(autouse=True, scope="module")
def _empty_tables_per_test_file(event_loop) -> Generator:
    """Each test file starts on empty tables when scripts/test.sh runs it (CC_TEST_DB_DISPOSABLE=1).

    One worker process runs many files against one private database. Several suites claim "the oldest queued job" or
    count rows globally, so rows another file committed made them order-dependent. The database is a throwaway
    created for this run, never a shared or live one: the flag is set only by the runner's worker.
    """
    if os.environ.get("CC_TEST_DB_DISPOSABLE") == "1":
        if "_test" not in (engine.url.database or ""):       # belt and braces: never wipe anything that is not a test DB
            raise RuntimeError("CC_TEST_DB_DISPOSABLE is set but the database name does not look like a test database")
        async def wipe():
            async with engine.begin() as conn:
                names = (await conn.execute(text(
                    "SELECT quote_ident(tablename) FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                ))).scalars().all()
                if names:
                    await conn.execute(text("TRUNCATE " + ", ".join(names) + " RESTART IDENTITY CASCADE"))
            await engine.dispose()
        asyncio.set_event_loop(event_loop)
        event_loop.run_until_complete(wipe())
    yield


@pytest.fixture(scope="session")
def api_key_headers() -> dict:
    """Return headers with API key for authenticated requests."""
    return {"X-API-Key": settings.website_api_key or "test-api-key"}


@pytest_asyncio.fixture
async def async_client() -> AsyncGenerator[AsyncClient, None]:
    """Create async HTTP client for testing."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture
async def authenticated_client(api_key_headers: dict) -> AsyncGenerator[AsyncClient, None]:
    """Create authenticated async HTTP client."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers=api_key_headers
    ) as client:
        yield client
