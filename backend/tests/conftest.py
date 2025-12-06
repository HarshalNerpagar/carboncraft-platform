"""
Test Configuration and Fixtures
"""

import asyncio
import pytest
from typing import AsyncGenerator, Generator

import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.core.config import settings
from app.core.database import Base, get_db


# Test database URL (use a separate test database)
TEST_DATABASE_URL = settings.database_url.replace('/carboncraft', '/carboncraft_test')


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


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
