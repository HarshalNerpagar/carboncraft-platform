"""Backup freshness health checks."""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class BackupHealthResult:
    """Result of backup health check."""
    healthy: bool
    last_backup_time: Optional[datetime]
    backup_age_hours: float
    backup_size_mb: float
    backup_path: str
    hourly_count: int
    daily_count: int
    weekly_count: int
    error_message: Optional[str]
    checked_at: datetime


class BackupHealthChecker:
    """Check backup freshness and integrity."""

    def __init__(
        self,
        backup_dir: str = "/opt/carboncraft/backups",
        max_age_hours: int = 25,
    ):
        """
        Initialize backup health checker.

        Args:
            backup_dir: Directory containing backups
            max_age_hours: Maximum age in hours before alerting
        """
        self.backup_dir = Path(backup_dir)
        self.max_age_hours = max_age_hours

    async def check_health(self) -> BackupHealthResult:
        """
        Check if backups are fresh and valid.

        Checks:
        - Latest backup exists
        - Backup is not older than max_age_hours
        - Backup file size is reasonable (>1MB)
        - Count of hourly/daily/weekly backups

        Returns:
            BackupHealthResult with backup status
        """
        try:
            # Count backups in each tier
            hourly_count = self._count_backups("hourly")
            daily_count = self._count_backups("daily")
            weekly_count = self._count_backups("weekly")

            # Find latest backup
            backup_file = self._find_latest_backup()

            if not backup_file or not backup_file.exists():
                return BackupHealthResult(
                    healthy=False,
                    last_backup_time=None,
                    backup_age_hours=999,
                    backup_size_mb=0,
                    backup_path="",
                    hourly_count=hourly_count,
                    daily_count=daily_count,
                    weekly_count=weekly_count,
                    error_message="No backup files found",
                    checked_at=datetime.now(timezone.utc),
                )

            # Get backup file stats
            stats = backup_file.stat()
            backup_time = datetime.fromtimestamp(stats.st_mtime, tz=timezone.utc)
            age_hours = (datetime.now(timezone.utc) - backup_time).total_seconds() / 3600
            size_mb = stats.st_size / 1024 / 1024

            # Determine health
            healthy = True
            error_message = None

            if age_hours > self.max_age_hours:
                healthy = False
                error_message = f"Backup is {age_hours:.1f} hours old (max: {self.max_age_hours}h)"
            elif size_mb < 1:
                healthy = False
                error_message = f"Backup file too small ({size_mb:.2f}MB)"

            return BackupHealthResult(
                healthy=healthy,
                last_backup_time=backup_time,
                backup_age_hours=round(age_hours, 2),
                backup_size_mb=round(size_mb, 2),
                backup_path=str(backup_file),
                hourly_count=hourly_count,
                daily_count=daily_count,
                weekly_count=weekly_count,
                error_message=error_message,
                checked_at=datetime.now(timezone.utc),
            )

        except Exception as e:
            logger.error("Backup health check failed", error=str(e))
            return BackupHealthResult(
                healthy=False,
                last_backup_time=None,
                backup_age_hours=999,
                backup_size_mb=0,
                backup_path="",
                hourly_count=0,
                daily_count=0,
                weekly_count=0,
                error_message=str(e),
                checked_at=datetime.now(timezone.utc),
            )

    def _find_latest_backup(self) -> Optional[Path]:
        """Find the most recent backup file."""
        # Check for latest symlinks first
        latest_paths = [
            self.backup_dir / "hourly" / "latest.tar.gz",
            self.backup_dir / "daily" / "latest.tar.gz",
            self.backup_dir / "weekly" / "latest.tar.gz",
        ]

        for path in latest_paths:
            if path.exists():
                # Resolve symlink to actual file
                resolved = path.resolve()
                if resolved.exists():
                    return resolved

        # Fall back to searching for backup files
        backup_files: List[Path] = []
        for tier in ["hourly", "daily", "weekly"]:
            tier_dir = self.backup_dir / tier
            if tier_dir.exists():
                backup_files.extend(tier_dir.glob("backup_*.tar.gz"))

        # Also check root backup directory
        if self.backup_dir.exists():
            backup_files.extend(self.backup_dir.glob("backup_*.tar.gz"))

        if not backup_files:
            return None

        # Return most recent by modification time
        return max(backup_files, key=lambda f: f.stat().st_mtime)

    def _count_backups(self, tier: str) -> int:
        """Count backup files in a tier directory."""
        tier_dir = self.backup_dir / tier
        if not tier_dir.exists():
            return 0
        return len(list(tier_dir.glob("backup_*.tar.gz")))
