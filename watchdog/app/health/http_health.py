"""HTTP endpoint health checks."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import httpx
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class HTTPHealthResult:
    """Result of an HTTP health check."""
    endpoint: str
    healthy: bool
    status_code: Optional[int]
    response_time_ms: float
    error_message: Optional[str]
    checked_at: datetime
    response_body: Optional[str] = None


class HTTPHealthChecker:
    """Check health of HTTP endpoints."""

    def __init__(self, timeout_seconds: float = 10.0):
        """
        Initialize HTTP health checker.

        Args:
            timeout_seconds: Request timeout in seconds
        """
        self.timeout = timeout_seconds

    async def check_endpoint(
        self,
        url: str,
        expected_status: int = 200,
        method: str = "GET",
        include_body: bool = False,
    ) -> HTTPHealthResult:
        """
        Check a single HTTP endpoint.

        Args:
            url: URL to check
            expected_status: Expected HTTP status code
            method: HTTP method to use
            include_body: Whether to include response body in result

        Returns:
            HTTPHealthResult with check results
        """
        start_time = datetime.now(timezone.utc)
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.request(method, url)
                response_time = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000

                healthy = response.status_code == expected_status
                error_msg = None
                if not healthy:
                    error_msg = f"Expected status {expected_status}, got {response.status_code}"

                return HTTPHealthResult(
                    endpoint=url,
                    healthy=healthy,
                    status_code=response.status_code,
                    response_time_ms=round(response_time, 2),
                    error_message=error_msg,
                    checked_at=datetime.now(timezone.utc),
                    response_body=response.text[:500] if include_body else None,
                )

        except httpx.TimeoutException:
            response_time = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
            return HTTPHealthResult(
                endpoint=url,
                healthy=False,
                status_code=None,
                response_time_ms=round(response_time, 2),
                error_message=f"Request timed out after {self.timeout}s",
                checked_at=datetime.now(timezone.utc),
            )

        except httpx.ConnectError as e:
            return HTTPHealthResult(
                endpoint=url,
                healthy=False,
                status_code=None,
                response_time_ms=0,
                error_message=f"Connection failed: {str(e)}",
                checked_at=datetime.now(timezone.utc),
            )

        except Exception as e:
            logger.error("HTTP health check failed", url=url, error=str(e))
            return HTTPHealthResult(
                endpoint=url,
                healthy=False,
                status_code=None,
                response_time_ms=0,
                error_message=str(e),
                checked_at=datetime.now(timezone.utc),
            )

    async def check_backend(self, base_url: str) -> HTTPHealthResult:
        """
        Check backend /health endpoint.

        Args:
            base_url: Backend base URL (e.g., http://backend:8000)

        Returns:
            HTTPHealthResult
        """
        return await self.check_endpoint(f"{base_url}/health", include_body=True)

    async def check_website(self, base_url: str) -> HTTPHealthResult:
        """
        Check website /api/health endpoint.

        Args:
            base_url: Website base URL (e.g., http://website:3000)

        Returns:
            HTTPHealthResult
        """
        return await self.check_endpoint(f"{base_url}/api/health", include_body=True)

    async def check_dashboard(self, base_url: str) -> HTTPHealthResult:
        """
        Check dashboard root endpoint.

        Args:
            base_url: Dashboard base URL (e.g., http://dashboard:80)

        Returns:
            HTTPHealthResult
        """
        return await self.check_endpoint(f"{base_url}/")
