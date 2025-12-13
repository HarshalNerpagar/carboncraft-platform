"""PostgreSQL connectivity and health checks."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import asyncpg
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class DatabaseHealthResult:
    """Result of a database health check."""
    healthy: bool
    connection_count: int
    max_connections: int
    database_size_mb: float
    response_time_ms: float
    version: Optional[str]
    error_message: Optional[str]
    checked_at: datetime


class DatabaseHealthChecker:
    """Check PostgreSQL database health."""

    def __init__(self, database_url: str):
        """
        Initialize database health checker.

        Args:
            database_url: PostgreSQL connection string (SQLAlchemy format)
        """
        # Convert from SQLAlchemy URL to asyncpg format
        self.database_url = database_url.replace(
            "postgresql+asyncpg://", "postgresql://"
        )

    async def check_health(self) -> DatabaseHealthResult:
        """
        Perform comprehensive database health check.

        Checks:
        - Connection count
        - Max connections
        - Database size
        - Query execution time

        Returns:
            DatabaseHealthResult with all metrics
        """
        start_time = datetime.now(timezone.utc)
        try:
            conn = await asyncpg.connect(self.database_url, timeout=10)
            try:
                # Check connection count
                conn_count = await conn.fetchval(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                )

                # Get max connections
                max_conn_str = await conn.fetchval("SHOW max_connections")
                max_conn = int(max_conn_str) if max_conn_str else 0

                # Get database size in MB
                db_size = await conn.fetchval("""
                    SELECT pg_database_size(current_database()) / 1024.0 / 1024.0
                """)

                # Get PostgreSQL version
                version = await conn.fetchval("SELECT version()")

                # Simple query to verify connectivity
                await conn.fetchval("SELECT 1")

                response_time = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000

                return DatabaseHealthResult(
                    healthy=True,
                    connection_count=conn_count or 0,
                    max_connections=max_conn,
                    database_size_mb=round(db_size or 0, 2),
                    response_time_ms=round(response_time, 2),
                    version=version.split(",")[0] if version else None,
                    error_message=None,
                    checked_at=datetime.now(timezone.utc),
                )

            finally:
                await conn.close()

        except asyncpg.PostgresConnectionError as e:
            logger.error("Database connection failed", error=str(e))
            return DatabaseHealthResult(
                healthy=False,
                connection_count=0,
                max_connections=0,
                database_size_mb=0,
                response_time_ms=0,
                version=None,
                error_message=f"Connection failed: {str(e)}",
                checked_at=datetime.now(timezone.utc),
            )

        except Exception as e:
            logger.error("Database health check failed", error=str(e))
            return DatabaseHealthResult(
                healthy=False,
                connection_count=0,
                max_connections=0,
                database_size_mb=0,
                response_time_ms=0,
                version=None,
                error_message=str(e),
                checked_at=datetime.now(timezone.utc),
            )
