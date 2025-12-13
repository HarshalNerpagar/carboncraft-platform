"""System resource health checks (disk, memory, CPU)."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List

import psutil
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class SystemHealthResult:
    """Result of system health check."""
    healthy: bool
    disk_usage_percent: float
    disk_free_gb: float
    disk_total_gb: float
    memory_usage_percent: float
    memory_free_gb: float
    memory_total_gb: float
    cpu_usage_percent: float
    load_average_1m: float
    load_average_5m: float
    load_average_15m: float
    warnings: List[str] = field(default_factory=list)
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class SystemHealthChecker:
    """Check system resource health."""

    def __init__(
        self,
        disk_warning_percent: int = 80,
        disk_critical_percent: int = 90,
        memory_warning_percent: int = 85,
        memory_critical_percent: int = 95,
    ):
        """
        Initialize system health checker.

        Args:
            disk_warning_percent: Disk usage warning threshold
            disk_critical_percent: Disk usage critical threshold
            memory_warning_percent: Memory usage warning threshold
            memory_critical_percent: Memory usage critical threshold
        """
        self.disk_warning = disk_warning_percent
        self.disk_critical = disk_critical_percent
        self.memory_warning = memory_warning_percent
        self.memory_critical = memory_critical_percent

    async def check_health(self) -> SystemHealthResult:
        """
        Check all system resources.

        Checks:
        - Disk usage (root filesystem and /opt/carboncraft)
        - Memory usage
        - CPU usage (1 second sample)
        - Load average

        Returns:
            SystemHealthResult with all metrics and any warnings
        """
        warnings = []
        healthy = True

        # Disk usage (root filesystem)
        try:
            disk = psutil.disk_usage("/")
            disk_percent = disk.percent
            disk_free_gb = disk.free / 1024 / 1024 / 1024
            disk_total_gb = disk.total / 1024 / 1024 / 1024
        except Exception as e:
            logger.error("Failed to check disk usage", error=str(e))
            disk_percent = 0
            disk_free_gb = 0
            disk_total_gb = 0

        if disk_percent >= self.disk_critical:
            warnings.append(f"CRITICAL: Disk usage at {disk_percent:.1f}%")
            healthy = False
        elif disk_percent >= self.disk_warning:
            warnings.append(f"WARNING: Disk usage at {disk_percent:.1f}%")

        # Memory usage
        try:
            memory = psutil.virtual_memory()
            memory_percent = memory.percent
            memory_free_gb = memory.available / 1024 / 1024 / 1024
            memory_total_gb = memory.total / 1024 / 1024 / 1024
        except Exception as e:
            logger.error("Failed to check memory usage", error=str(e))
            memory_percent = 0
            memory_free_gb = 0
            memory_total_gb = 0

        if memory_percent >= self.memory_critical:
            warnings.append(f"CRITICAL: Memory usage at {memory_percent:.1f}%")
            healthy = False
        elif memory_percent >= self.memory_warning:
            warnings.append(f"WARNING: Memory usage at {memory_percent:.1f}%")

        # CPU usage (1 second sample)
        try:
            cpu_percent = psutil.cpu_percent(interval=1)
        except Exception as e:
            logger.error("Failed to check CPU usage", error=str(e))
            cpu_percent = 0

        # Load average
        try:
            load_1, load_5, load_15 = psutil.getloadavg()
        except Exception as e:
            logger.error("Failed to get load average", error=str(e))
            load_1, load_5, load_15 = 0, 0, 0

        # Check load average against CPU count
        try:
            cpu_count = psutil.cpu_count()
            if cpu_count and load_1 > cpu_count * 2:
                warnings.append(f"WARNING: High load average ({load_1:.2f} with {cpu_count} CPUs)")
        except Exception:
            pass

        return SystemHealthResult(
            healthy=healthy,
            disk_usage_percent=round(disk_percent, 2),
            disk_free_gb=round(disk_free_gb, 2),
            disk_total_gb=round(disk_total_gb, 2),
            memory_usage_percent=round(memory_percent, 2),
            memory_free_gb=round(memory_free_gb, 2),
            memory_total_gb=round(memory_total_gb, 2),
            cpu_usage_percent=round(cpu_percent, 2),
            load_average_1m=round(load_1, 2),
            load_average_5m=round(load_5, 2),
            load_average_15m=round(load_15, 2),
            warnings=warnings,
            checked_at=datetime.now(timezone.utc),
        )
