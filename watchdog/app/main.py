"""CarbonCraft Watchdog Service - Main Entry Point."""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator, Optional
from uuid import uuid4

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from sqlalchemy import delete, select

from app.config import settings
from app.health.docker_health import DockerHealthChecker, ContainerState
from app.health.http_health import HTTPHealthChecker
from app.health.database_health import DatabaseHealthChecker
from app.health.redis_health import RedisHealthChecker
from app.health.system_health import SystemHealthChecker
from app.health.backup_health import BackupHealthChecker
from app.healing.level_one import LevelOneHealer
from app.healing.level_two import LevelTwoHealer
from app.healing.level_three import LevelThreeEscalator
from app.healing.healing_engine import HealingEngine
from app.notifications.whatsapp_notifier import WhatsAppNotifier
from app.notifications.notification_manager import NotificationManager
from app.storage.models import (
    Issue,
    IssueType,
    IssueSeverity,
    IssueStatus,
    HealingAttempt,
    HealthMetric,
)
from app.storage.database import init_db, close_db, get_db

# ===========================================
# Logging Configuration
# ===========================================

def configure_logging():
    """Configure structured logging."""
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, settings.log_level),
    )

    if settings.log_format == "json":
        structlog.configure(
            processors=[
                structlog.stdlib.filter_by_level,
                structlog.stdlib.add_logger_name,
                structlog.stdlib.add_log_level,
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.processors.UnicodeDecoder(),
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.stdlib.BoundLogger,
            context_class=dict,
            logger_factory=structlog.stdlib.LoggerFactory(),
            cache_logger_on_first_use=True,
        )
    else:
        structlog.configure(
            processors=[
                structlog.stdlib.filter_by_level,
                structlog.stdlib.add_logger_name,
                structlog.stdlib.add_log_level,
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.dev.ConsoleRenderer(),
            ],
            wrapper_class=structlog.stdlib.BoundLogger,
            context_class=dict,
            logger_factory=structlog.stdlib.LoggerFactory(),
            cache_logger_on_first_use=True,
        )

configure_logging()
logger = structlog.get_logger(__name__)

# ===========================================
# Initialize Components
# ===========================================

# Health Checkers
docker_checker = DockerHealthChecker()
docker_checker.set_monitored_containers(settings.containers_list)

http_checker = HTTPHealthChecker(timeout_seconds=10.0)
db_checker = DatabaseHealthChecker(settings.database_url)
redis_checker = RedisHealthChecker(settings.redis_url)
system_checker = SystemHealthChecker(
    disk_warning_percent=settings.disk_usage_warning_percent,
    disk_critical_percent=settings.disk_usage_critical_percent,
    memory_warning_percent=settings.memory_usage_warning_percent,
    memory_critical_percent=settings.memory_usage_critical_percent,
)
backup_checker = BackupHealthChecker(
    backup_dir="/opt/carboncraft/backups",
    max_age_hours=settings.backup_max_age_hours,
)

# Notification System
notifier = WhatsAppNotifier(
    access_token=settings.whatsapp_token or "",
    phone_number_id=settings.whatsapp_phone_number_id or "",
    admin_phones=settings.admin_phones_list,
    template_name=settings.whatsapp_alert_template,
)
notification_manager = NotificationManager(
    notifier=notifier,
    cooldown_minutes=settings.alert_cooldown_minutes,
    max_per_hour=settings.max_alerts_per_hour,
)

# Healing System
level_one = LevelOneHealer(
    docker_checker=docker_checker,
    redis_checker=redis_checker,
)
level_two = LevelTwoHealer(
    cli_path=settings.claude_cli_path,
    work_dir=settings.claude_work_dir,
    timeout_seconds=settings.claude_timeout_seconds,
)
level_three = LevelThreeEscalator(notifier=notifier, manager=notification_manager)

healing_engine = HealingEngine(
    level_one=level_one,
    level_two=level_two,
    level_three=level_three,
    max_level_one_attempts=settings.max_restart_attempts,
    level_one_cooldown_minutes=settings.restart_cooldown_minutes,
    level_two_cooldown_minutes=settings.claude_invocation_cooldown_minutes,
)

# Scheduler
scheduler = AsyncIOScheduler()

# Track stats
check_stats = {
    "total_checks": 0,
    "issues_found": 0,
    "healed_level_1": 0,
    "healed_level_2": 0,
    "escalated_level_3": 0,
    "last_check": None,
}

# ===========================================
# Health Check Logic
# ===========================================

async def run_health_checks():
    """Execute all health checks and trigger healing if needed."""
    global check_stats

    check_time = datetime.now(timezone.utc)
    logger.info("Running health checks", timestamp=check_time.isoformat())
    check_stats["total_checks"] += 1
    check_stats["last_check"] = check_time.isoformat()

    issues: list[Issue] = []

    try:
        # Run all checks in parallel
        results = await asyncio.gather(
            docker_checker.check_all_containers(),
            http_checker.check_backend(settings.backend_url),
            http_checker.check_website(settings.website_url),
            http_checker.check_dashboard(settings.dashboard_url),
            db_checker.check_health(),
            redis_checker.check_health(),
            system_checker.check_health(),
            backup_checker.check_health(),
            return_exceptions=True,
        )

        docker_results, http_backend, http_website, http_dashboard, \
            db_result, redis_result, system_result, backup_result = results

        # Process Docker container results
        if isinstance(docker_results, dict):
            for name, health in docker_results.items():
                # Store metrics if enabled
                if settings.store_metrics and not isinstance(health, Exception):
                    await store_metric(
                        name, "memory_mb", health.memory_usage_mb, "MB"
                    )
                    await store_metric(
                        name, "cpu_percent", health.cpu_percent, "percent"
                    )

                # Check for issues
                if health.state == ContainerState.UNHEALTHY:
                    issues.append(create_issue(
                        component=name,
                        issue_type=IssueType.CONTAINER_UNHEALTHY,
                        severity=IssueSeverity.CRITICAL,
                        message=f"Container {name} is unhealthy",
                        details={
                            "status": health.status,
                            "restart_count": health.restart_count,
                        },
                    ))
                elif health.state == ContainerState.STOPPED:
                    issues.append(create_issue(
                        component=name,
                        issue_type=IssueType.CONTAINER_STOPPED,
                        severity=IssueSeverity.CRITICAL,
                        message=f"Container {name} is stopped",
                        details={"status": health.status},
                    ))
                elif health.state == ContainerState.NOT_FOUND:
                    issues.append(create_issue(
                        component=name,
                        issue_type=IssueType.CONTAINER_NOT_FOUND,
                        severity=IssueSeverity.CRITICAL,
                        message=f"Container {name} not found",
                    ))

        # Process HTTP health results
        for result, component in [
            (http_backend, "backend"),
            (http_website, "website"),
            (http_dashboard, "dashboard"),
        ]:
            if isinstance(result, Exception):
                issues.append(create_issue(
                    component=component,
                    issue_type=IssueType.HTTP_ENDPOINT_DOWN,
                    severity=IssueSeverity.ERROR,
                    message=f"HTTP check failed: {str(result)}",
                ))
            elif not result.healthy:
                issues.append(create_issue(
                    component=component,
                    issue_type=IssueType.HTTP_ENDPOINT_DOWN,
                    severity=IssueSeverity.ERROR,
                    message=result.error_message or f"{component} endpoint unhealthy",
                    details={
                        "status_code": result.status_code,
                        "response_time_ms": result.response_time_ms,
                    },
                ))
            elif settings.store_metrics:
                await store_metric(
                    component, "response_time_ms",
                    result.response_time_ms, "ms"
                )

        # Process database health
        if isinstance(db_result, Exception):
            issues.append(create_issue(
                component="postgres",
                issue_type=IssueType.DATABASE_UNHEALTHY,
                severity=IssueSeverity.CRITICAL,
                message=f"Database check failed: {str(db_result)}",
            ))
        elif not db_result.healthy:
            issues.append(create_issue(
                component="postgres",
                issue_type=IssueType.DATABASE_UNHEALTHY,
                severity=IssueSeverity.CRITICAL,
                message=db_result.error_message or "Database unhealthy",
            ))
        elif settings.store_metrics:
            await store_metric(
                "postgres", "connections",
                db_result.connection_count, "count"
            )
            await store_metric(
                "postgres", "response_time_ms",
                db_result.response_time_ms, "ms"
            )

        # Process Redis health
        if isinstance(redis_result, Exception):
            issues.append(create_issue(
                component="redis",
                issue_type=IssueType.REDIS_UNHEALTHY,
                severity=IssueSeverity.ERROR,
                message=f"Redis check failed: {str(redis_result)}",
            ))
        elif not redis_result.healthy:
            issues.append(create_issue(
                component="redis",
                issue_type=IssueType.REDIS_UNHEALTHY,
                severity=IssueSeverity.ERROR,
                message=redis_result.error_message or "Redis unhealthy",
            ))
        else:
            if redis_result.memory_usage_percent > 90:
                issues.append(create_issue(
                    component="redis",
                    issue_type=IssueType.REDIS_HIGH_MEMORY,
                    severity=IssueSeverity.WARNING,
                    message=f"Redis memory at {redis_result.memory_usage_percent:.1f}%",
                    details={
                        "used_mb": redis_result.used_memory_mb,
                        "max_mb": redis_result.max_memory_mb,
                    },
                ))
            if settings.store_metrics:
                await store_metric(
                    "redis", "memory_mb",
                    redis_result.used_memory_mb, "MB"
                )
                await store_metric(
                    "redis", "clients",
                    redis_result.connected_clients, "count"
                )

        # Process system health
        if isinstance(system_result, Exception):
            logger.error("System check failed", error=str(system_result))
        elif not system_result.healthy:
            for warning in system_result.warnings:
                if "Disk" in warning:
                    issues.append(create_issue(
                        component="system",
                        issue_type=IssueType.HIGH_DISK_USAGE,
                        severity=IssueSeverity.CRITICAL if "CRITICAL" in warning else IssueSeverity.WARNING,
                        message=warning,
                        details={
                            "disk_percent": system_result.disk_usage_percent,
                            "disk_free_gb": system_result.disk_free_gb,
                        },
                    ))
                elif "Memory" in warning:
                    issues.append(create_issue(
                        component="system",
                        issue_type=IssueType.HIGH_MEMORY,
                        severity=IssueSeverity.CRITICAL if "CRITICAL" in warning else IssueSeverity.WARNING,
                        message=warning,
                        details={
                            "memory_percent": system_result.memory_usage_percent,
                            "memory_free_gb": system_result.memory_free_gb,
                        },
                    ))

            if settings.store_metrics:
                await store_metric(
                    "system", "disk_percent",
                    system_result.disk_usage_percent, "percent"
                )
                await store_metric(
                    "system", "memory_percent",
                    system_result.memory_usage_percent, "percent"
                )
                await store_metric(
                    "system", "cpu_percent",
                    system_result.cpu_usage_percent, "percent"
                )

        # Process backup health
        if isinstance(backup_result, Exception):
            issues.append(create_issue(
                component="backup",
                issue_type=IssueType.BACKUP_MISSING,
                severity=IssueSeverity.WARNING,
                message=f"Backup check failed: {str(backup_result)}",
            ))
        elif not backup_result.healthy:
            issues.append(create_issue(
                component="backup",
                issue_type=IssueType.BACKUP_STALE,
                severity=IssueSeverity.WARNING,
                message=backup_result.error_message or "Backup is stale",
                details={
                    "age_hours": backup_result.backup_age_hours,
                    "path": backup_result.backup_path,
                },
            ))

        # Process found issues
        check_stats["issues_found"] += len(issues)

        for issue in issues:
            logger.warning(
                "Issue detected",
                component=issue.component,
                type=issue.issue_type.value,
                severity=issue.severity.value,
                message=issue.message,
            )

            # Trigger healing
            try:
                result = await healing_engine.heal(issue)

                # Update stats
                if result.success:
                    if result.level.value == 1:
                        check_stats["healed_level_1"] += 1
                        # Send recovery notification
                        await notification_manager.send_recovery(
                            issue.component,
                            issue.issue_type.value,
                            1,
                        )
                    elif result.level.value == 2:
                        check_stats["healed_level_2"] += 1
                        await notification_manager.send_recovery(
                            issue.component,
                            issue.issue_type.value,
                            2,
                        )
                else:
                    if result.level.value == 3:
                        check_stats["escalated_level_3"] += 1

                # Store healing attempt
                await store_healing_attempt(issue, result)

                logger.info(
                    "Healing attempt complete",
                    component=issue.component,
                    level=result.level.value,
                    success=result.success,
                    action=result.action_taken,
                )

            except Exception as e:
                logger.error(
                    "Healing failed with exception",
                    component=issue.component,
                    error=str(e),
                )
                # Try to notify about the failure
                await notification_manager.send_alert(issue)

        logger.info(
            "Health check complete",
            issues_found=len(issues),
            duration_ms=round(
                (datetime.now(timezone.utc) - check_time).total_seconds() * 1000
            ),
        )

    except Exception as e:
        logger.error("Health check failed with exception", error=str(e))


def create_issue(
    component: str,
    issue_type: IssueType,
    severity: IssueSeverity,
    message: str,
    details: Optional[dict] = None,
) -> Issue:
    """Create an Issue object."""
    return Issue(
        id=str(uuid4()),
        component=component,
        issue_type=issue_type,
        severity=severity,
        status=IssueStatus.OPEN,
        message=message,
        details=details,
        first_seen=datetime.now(timezone.utc),
        last_seen=datetime.now(timezone.utc),
        occurrence_count=1,
    )


async def store_metric(
    component: str,
    metric_name: str,
    value: float,
    unit: str,
) -> None:
    """Store a health metric in the database."""
    if not settings.store_metrics:
        return

    try:
        async with get_db() as db:
            metric = HealthMetric(
                id=str(uuid4()),
                metric_name=metric_name,
                component=component,
                value=value,
                unit=unit,
                recorded_at=datetime.now(timezone.utc),
            )
            db.add(metric)
    except Exception as e:
        logger.debug("Failed to store metric", error=str(e))


METRICS_PRUNE_BATCH = 20000


async def prune_old_metrics() -> None:
    """Apply metrics_retention_days to watchdog_health_metrics (scheduled daily).

    ~27k rows a day accrue; without this the table grew to 9.6M rows (71% of the
    database). Small batches, each its own transaction, keep locks and WAL short.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.metrics_retention_days)
    oldest = (
        select(HealthMetric.id)
        .where(HealthMetric.recorded_at < cutoff)
        .order_by(HealthMetric.recorded_at)
        .limit(METRICS_PRUNE_BATCH)
    )
    total = 0
    try:
        while True:
            async with get_db() as db:
                result = await db.execute(
                    delete(HealthMetric)
                    .where(HealthMetric.id.in_(oldest.scalar_subquery()))
                    .execution_options(synchronize_session=False)
                )
            total += result.rowcount or 0
            if (result.rowcount or 0) < METRICS_PRUNE_BATCH:
                break
            await asyncio.sleep(0.5)
        logger.info("Pruned old health metrics", deleted=total,
                    retention_days=settings.metrics_retention_days)
    except Exception as e:
        logger.warning("Metrics retention prune failed", deleted=total, error=str(e))


async def store_healing_attempt(issue: Issue, result) -> None:
    """Store a healing attempt in the database."""
    try:
        async with get_db() as db:
            attempt = HealingAttempt(
                id=str(uuid4()),
                issue_id=issue.id,
                level=result.level.value,
                action=result.action_taken,
                success=result.success,
                output=result.output[:2000] if result.output else None,
                duration_seconds=result.duration_seconds,
                attempted_at=datetime.now(timezone.utc),
            )
            db.add(attempt)
    except Exception as e:
        logger.debug("Failed to store healing attempt", error=str(e))


# ===========================================
# FastAPI Application
# ===========================================

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager."""
    logger.info(
        "Starting CarbonCraft Watchdog Service",
        check_interval=settings.check_interval_seconds,
        containers=settings.containers_list,
    )

    # Initialize database
    try:
        await init_db()
        logger.info("Database initialized")
    except Exception as e:
        logger.error("Failed to initialize database", error=str(e))
        # Continue without database - metrics won't be stored

    # Start scheduler
    scheduler.add_job(
        run_health_checks,
        "interval",
        seconds=settings.check_interval_seconds,
        id="health_checks",
        replace_existing=True,
        max_instances=1,  # Prevent overlapping checks
    )
    # Daily retention at 21:15 UTC (02:45 IST), clear of the backup cron times.
    scheduler.add_job(
        prune_old_metrics,
        "cron",
        hour=21,
        minute=15,
        timezone="UTC",
        id="metrics_retention",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.start()
    logger.info("Scheduler started", interval=settings.check_interval_seconds)

    # Run initial health check after a short delay
    await asyncio.sleep(5)
    await run_health_checks()

    yield

    # Shutdown
    scheduler.shutdown()
    await close_db()
    logger.info("Watchdog service stopped")


app = FastAPI(
    title="CarbonCraft Watchdog",
    description="Infrastructure monitoring and auto-healing service",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health():
    """Watchdog health check endpoint."""
    return {
        "status": "healthy",
        "service": "watchdog",
        "scheduler_running": scheduler.running,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/status")
async def status():
    """Get current watchdog status and statistics."""
    next_run = None
    job = scheduler.get_job("health_checks")
    if job and job.next_run_time:
        next_run = job.next_run_time.isoformat()

    return {
        "scheduler_running": scheduler.running,
        "check_interval_seconds": settings.check_interval_seconds,
        "next_run": next_run,
        "stats": check_stats,
        "notifications": notification_manager.get_stats(),
    }


@app.get("/config")
async def config():
    """Get current configuration (redacted)."""
    return {
        "check_interval_seconds": settings.check_interval_seconds,
        "monitored_containers": settings.containers_list,
        "admin_phones": [p[-4:] for p in settings.admin_phones_list],  # Last 4 digits only
        "thresholds": {
            "disk_warning": settings.disk_usage_warning_percent,
            "disk_critical": settings.disk_usage_critical_percent,
            "memory_warning": settings.memory_usage_warning_percent,
            "memory_critical": settings.memory_usage_critical_percent,
            "backup_max_age_hours": settings.backup_max_age_hours,
        },
        "healing": {
            "max_restart_attempts": settings.max_restart_attempts,
            "restart_cooldown_minutes": settings.restart_cooldown_minutes,
            "claude_timeout_seconds": settings.claude_timeout_seconds,
        },
        "alerts": {
            "cooldown_minutes": settings.alert_cooldown_minutes,
            "max_per_hour": settings.max_alerts_per_hour,
        },
    }


@app.post("/check")
async def trigger_check():
    """Manually trigger a health check."""
    await run_health_checks()
    return {
        "status": "completed",
        "stats": check_stats,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
