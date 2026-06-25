"""
CarbonCraft AI System - Database Configuration

Async SQLAlchemy setup with PostgreSQL (asyncpg driver).
Includes session management and FastAPI dependency injection.
"""

import os
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import settings


# ===========================================
# Async Engine Configuration
# ===========================================
# Pool is PER WORKER. Keep workers * (pool_size + max_overflow) safely under
# Postgres max_connections (200), leaving room for the scheduler/watchdog/queue.
# Defaults (15 + 10 = 25/worker) → 2 workers ≈ 50, 3 ≈ 75 — comfortable headroom.
_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "15"))
_MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "10"))

engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,  # Log SQL queries in debug mode
    poolclass=NullPool if settings.environment == "testing" else None,
    pool_pre_ping=True,  # Verify connections before using
    pool_size=_POOL_SIZE,
    max_overflow=_MAX_OVERFLOW,
)


# ===========================================
# Async Session Factory
# ===========================================
async_session_maker = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


# ===========================================
# Base Model Class
# ===========================================
class Base(DeclarativeBase):
    """
    Base class for all SQLAlchemy models.

    All models should inherit from this class to be included
    in migrations and have access to common functionality.
    """

    pass


# ===========================================
# FastAPI Dependency
# ===========================================
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that provides a database session.

    Usage:
        @app.get("/items")
        async def get_items(db: AsyncSession = Depends(get_db)):
            ...

    Yields:
        AsyncSession: Database session that auto-closes after request
    """
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# ===========================================
# Database Lifecycle Functions
# ===========================================
async def init_db() -> None:
    """
    Initialize database connection and create tables.

    Call this during application startup.
    """
    async with engine.begin() as conn:
        # Import all models here to ensure they're registered
        # from app.models import Customer, Conversation, Message, Order, FollowUp
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """
    Close database connections.

    Call this during application shutdown.
    """
    await engine.dispose()
