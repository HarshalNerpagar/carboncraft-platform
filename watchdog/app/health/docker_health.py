"""Docker container health monitoring via Docker API."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional
from enum import Enum

import docker
from docker.errors import NotFound as DockerNotFound
import structlog

logger = structlog.get_logger(__name__)


class ContainerState(str, Enum):
    """Possible container health states."""
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    STARTING = "starting"
    STOPPED = "stopped"
    NOT_FOUND = "not_found"
    ERROR = "error"


@dataclass
class ContainerHealth:
    """Health status of a Docker container."""
    name: str
    state: ContainerState
    status: str
    restart_count: int
    uptime_seconds: int
    memory_usage_mb: float
    memory_limit_mb: float
    cpu_percent: float
    last_check: datetime
    error_message: Optional[str] = None


class DockerHealthChecker:
    """Check health of Docker containers via Docker API."""

    def __init__(self, monitored_containers: Optional[List[str]] = None):
        """
        Initialize Docker health checker.

        Args:
            monitored_containers: List of container names to monitor.
                                  If None, uses default list from config.
        """
        # Use explicit Unix socket connection to avoid http+docker scheme issues
        self.client = docker.DockerClient(base_url='unix://var/run/docker.sock')
        self._monitored = monitored_containers or []

    def set_monitored_containers(self, containers: List[str]) -> None:
        """Set the list of containers to monitor."""
        self._monitored = containers

    async def check_all_containers(self) -> Dict[str, ContainerHealth]:
        """Check health of all monitored containers."""
        results = {}

        # Run checks in parallel using asyncio
        tasks = [
            self._check_container_async(name)
            for name in self._monitored
        ]

        health_results = await asyncio.gather(*tasks, return_exceptions=True)

        for name, result in zip(self._monitored, health_results):
            if isinstance(result, Exception):
                results[name] = ContainerHealth(
                    name=name,
                    state=ContainerState.ERROR,
                    status="error",
                    restart_count=0,
                    uptime_seconds=0,
                    memory_usage_mb=0,
                    memory_limit_mb=0,
                    cpu_percent=0,
                    last_check=datetime.now(timezone.utc),
                    error_message=str(result),
                )
            else:
                results[name] = result

        return results

    async def _check_container_async(self, name: str) -> ContainerHealth:
        """Async wrapper for container check."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._check_container_sync, name)

    def _check_container_sync(self, name: str) -> ContainerHealth:
        """Check health of a specific container (sync)."""
        try:
            container = self.client.containers.get(name)
            attrs = container.attrs

            # Get container status
            container_status = container.status

            # Get health check status if available
            health_status = attrs.get("State", {}).get("Health", {}).get("Status", "none")

            # Determine state
            if container_status != "running":
                state = ContainerState.STOPPED
            elif health_status == "healthy":
                state = ContainerState.HEALTHY
            elif health_status == "unhealthy":
                state = ContainerState.UNHEALTHY
            elif health_status == "starting":
                state = ContainerState.STARTING
            elif health_status == "none":
                # No healthcheck configured, consider healthy if running
                state = ContainerState.HEALTHY
            else:
                state = ContainerState.UNHEALTHY

            # Calculate uptime
            started_at = attrs.get("State", {}).get("StartedAt", "")
            uptime = self._calculate_uptime(started_at)

            # Get resource stats (this is blocking)
            try:
                stats = container.stats(stream=False)
                mem_usage = stats.get("memory_stats", {}).get("usage", 0) / 1024 / 1024
                mem_limit = stats.get("memory_stats", {}).get("limit", 0) / 1024 / 1024
                cpu_percent = self._calculate_cpu_percent(stats)
            except Exception as e:
                logger.warning("Failed to get container stats", container=name, error=str(e))
                mem_usage = 0
                mem_limit = 0
                cpu_percent = 0

            return ContainerHealth(
                name=name,
                state=state,
                status=container_status,
                restart_count=attrs.get("RestartCount", 0),
                uptime_seconds=uptime,
                memory_usage_mb=round(mem_usage, 2),
                memory_limit_mb=round(mem_limit, 2),
                cpu_percent=round(cpu_percent, 2),
                last_check=datetime.now(timezone.utc),
            )

        except DockerNotFound:
            return ContainerHealth(
                name=name,
                state=ContainerState.NOT_FOUND,
                status="not_found",
                restart_count=0,
                uptime_seconds=0,
                memory_usage_mb=0,
                memory_limit_mb=0,
                cpu_percent=0,
                last_check=datetime.now(timezone.utc),
                error_message=f"Container {name} not found",
            )
        except Exception as e:
            logger.error("Docker health check failed", container=name, error=str(e))
            return ContainerHealth(
                name=name,
                state=ContainerState.ERROR,
                status="error",
                restart_count=0,
                uptime_seconds=0,
                memory_usage_mb=0,
                memory_limit_mb=0,
                cpu_percent=0,
                last_check=datetime.now(timezone.utc),
                error_message=str(e),
            )

    def _calculate_uptime(self, started_at: str) -> int:
        """Calculate uptime in seconds from started_at timestamp."""
        if not started_at:
            return 0
        try:
            # Handle Docker's timestamp format
            started_at = started_at.replace("Z", "+00:00")
            # Remove nanoseconds if present (keep only microseconds)
            if "." in started_at:
                parts = started_at.split(".")
                if len(parts) == 2:
                    frac = parts[1]
                    # Find where timezone starts
                    tz_idx = -1
                    for i, c in enumerate(frac):
                        if c in "+-":
                            tz_idx = i
                            break
                    if tz_idx > 0:
                        # Keep only 6 digits of fractional seconds
                        frac_part = frac[:min(6, tz_idx)]
                        tz_part = frac[tz_idx:]
                        started_at = f"{parts[0]}.{frac_part}{tz_part}"

            start_time = datetime.fromisoformat(started_at)
            return int((datetime.now(timezone.utc) - start_time).total_seconds())
        except Exception as e:
            logger.debug("Failed to parse started_at", value=started_at, error=str(e))
            return 0

    def _calculate_cpu_percent(self, stats: dict) -> float:
        """Calculate CPU percentage from Docker stats."""
        try:
            cpu_stats = stats.get("cpu_stats", {})
            precpu_stats = stats.get("precpu_stats", {})

            cpu_delta = (
                cpu_stats.get("cpu_usage", {}).get("total_usage", 0) -
                precpu_stats.get("cpu_usage", {}).get("total_usage", 0)
            )
            system_delta = (
                cpu_stats.get("system_cpu_usage", 0) -
                precpu_stats.get("system_cpu_usage", 0)
            )

            num_cpus = len(cpu_stats.get("cpu_usage", {}).get("percpu_usage", [1]))

            if system_delta > 0 and cpu_delta > 0:
                return (cpu_delta / system_delta) * num_cpus * 100

        except Exception as e:
            logger.debug("Failed to calculate CPU percent", error=str(e))

        return 0.0

    async def restart_container(self, name: str, timeout: int = 30) -> bool:
        """
        Restart a container.

        Args:
            name: Container name
            timeout: Timeout in seconds

        Returns:
            True if restart succeeded, False otherwise
        """
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                self._restart_container_sync,
                name,
                timeout,
            )
            logger.info("Container restarted", container=name)
            return True
        except Exception as e:
            logger.error("Failed to restart container", container=name, error=str(e))
            return False

    def _restart_container_sync(self, name: str, timeout: int) -> None:
        """Restart container synchronously."""
        container = self.client.containers.get(name)
        container.restart(timeout=timeout)
