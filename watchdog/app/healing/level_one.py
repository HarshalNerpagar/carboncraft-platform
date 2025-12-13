"""Level 1 healing: Simple automated fixes."""

from dataclasses import dataclass
from typing import Optional

import structlog

from app.health.docker_health import DockerHealthChecker
from app.health.redis_health import RedisHealthChecker
from app.storage.models import Issue, IssueType

logger = structlog.get_logger(__name__)


@dataclass
class LevelOneResult:
    """Result of a Level 1 healing attempt."""
    success: bool
    action_taken: str
    output: Optional[str]
    next_action: Optional[str]


class LevelOneHealer:
    """
    Level 1 healing actions:
    - Restart unhealthy/stopped containers
    - Clear Redis cache when memory is high
    - Basic recovery operations that don't require analysis
    """

    def __init__(
        self,
        docker_checker: DockerHealthChecker,
        redis_checker: RedisHealthChecker,
    ):
        """
        Initialize Level 1 healer.

        Args:
            docker_checker: Docker health checker with restart capability
            redis_checker: Redis health checker with cache flush capability
        """
        self.docker = docker_checker
        self.redis = redis_checker

    async def heal(self, issue: Issue) -> LevelOneResult:
        """
        Execute Level 1 healing based on issue type.

        Args:
            issue: The issue to heal

        Returns:
            LevelOneResult with outcome
        """
        logger.info(
            "Attempting Level 1 healing",
            component=issue.component,
            issue_type=issue.issue_type.value,
        )

        # Container issues - restart the container
        if issue.issue_type in (
            IssueType.CONTAINER_UNHEALTHY,
            IssueType.CONTAINER_STOPPED,
        ):
            return await self._restart_container(issue.component)

        # HTTP endpoint down - restart the associated container
        if issue.issue_type == IssueType.HTTP_ENDPOINT_DOWN:
            container_map = {
                "backend": "carboncraft_backend",
                "website": "carboncraft_website",
                "dashboard": "carboncraft_dashboard",
            }
            container = container_map.get(issue.component)
            if container:
                return await self._restart_container(container)
            return LevelOneResult(
                success=False,
                action_taken=f"No container mapping for {issue.component}",
                output=None,
                next_action="Escalate to Level 2",
            )

        # Database unhealthy - restart PostgreSQL
        if issue.issue_type == IssueType.DATABASE_UNHEALTHY:
            return await self._restart_container("carboncraft_postgres")

        # Redis unhealthy - restart Redis
        if issue.issue_type == IssueType.REDIS_UNHEALTHY:
            return await self._restart_container("carboncraft_redis")

        # Redis high memory - flush cache
        if issue.issue_type == IssueType.REDIS_HIGH_MEMORY:
            return await self._flush_redis_cache()

        # High memory - try clearing Redis cache to free memory
        if issue.issue_type == IssueType.HIGH_MEMORY:
            result = await self._flush_redis_cache()
            if not result.success:
                result.next_action = "Escalate to Level 2"
            return result

        # High disk usage - no Level 1 action possible
        if issue.issue_type == IssueType.HIGH_DISK_USAGE:
            return LevelOneResult(
                success=False,
                action_taken="No Level 1 action for disk issues",
                output="Disk cleanup requires analysis",
                next_action="Escalate to Level 2",
            )

        # Backup issues - no Level 1 action
        if issue.issue_type in (IssueType.BACKUP_STALE, IssueType.BACKUP_MISSING):
            return LevelOneResult(
                success=False,
                action_taken="No Level 1 action for backup issues",
                output="Backup issues require investigation",
                next_action="Escalate to Level 2",
            )

        # Unknown issue type
        return LevelOneResult(
            success=False,
            action_taken=f"No Level 1 action defined for {issue.issue_type.value}",
            output=None,
            next_action="Escalate to Level 2",
        )

    async def _restart_container(self, container_name: str) -> LevelOneResult:
        """
        Restart a Docker container.

        Args:
            container_name: Name of container to restart

        Returns:
            LevelOneResult with outcome
        """
        logger.info("Restarting container", container=container_name)

        try:
            success = await self.docker.restart_container(container_name, timeout=30)

            if success:
                return LevelOneResult(
                    success=True,
                    action_taken=f"Restarted container {container_name}",
                    output="Container restarted successfully",
                    next_action=None,
                )
            else:
                return LevelOneResult(
                    success=False,
                    action_taken=f"Failed to restart {container_name}",
                    output="Restart command failed",
                    next_action="Escalate to Level 2",
                )

        except Exception as e:
            logger.error(
                "Container restart failed",
                container=container_name,
                error=str(e),
            )
            return LevelOneResult(
                success=False,
                action_taken=f"Exception restarting {container_name}",
                output=str(e),
                next_action="Escalate to Level 2",
            )

    async def _flush_redis_cache(self) -> LevelOneResult:
        """
        Flush Redis cache to free memory.

        Only flushes cache keys, preserves session/lock data.

        Returns:
            LevelOneResult with outcome
        """
        logger.info("Flushing Redis cache")

        try:
            deleted = await self.redis.flush_cache_pattern("cache:*")

            if deleted > 0:
                return LevelOneResult(
                    success=True,
                    action_taken="Flushed Redis cache",
                    output=f"Deleted {deleted} cache keys",
                    next_action=None,
                )
            else:
                return LevelOneResult(
                    success=True,
                    action_taken="Redis cache flush attempted",
                    output="No cache keys found to delete",
                    next_action=None,
                )

        except Exception as e:
            logger.error("Redis cache flush failed", error=str(e))
            return LevelOneResult(
                success=False,
                action_taken="Failed to flush Redis cache",
                output=str(e),
                next_action="Escalate to Level 2",
            )
