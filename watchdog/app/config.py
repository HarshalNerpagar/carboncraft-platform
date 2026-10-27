"""Watchdog configuration with strict validation using Pydantic settings."""

from typing import List, Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class WatchdogSettings(BaseSettings):
    """
    Watchdog service configuration.

    All settings can be overridden via environment variables prefixed with WATCHDOG_.
    Example: WATCHDOG_CHECK_INTERVAL_SECONDS=120
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="WATCHDOG_",
        case_sensitive=False,
        extra="ignore",
    )

    # ===========================================
    # Check Intervals
    # ===========================================
    check_interval_seconds: int = Field(
        default=60,
        ge=30,
        le=300,
        description="Health check frequency in seconds",
    )

    # ===========================================
    # Database Connection
    # ===========================================
    database_url: str = Field(
        default="postgresql+asyncpg://carboncraft:carboncraft@postgres:5432/carboncraft_db",
        description="PostgreSQL connection string (asyncpg format)",
    )

    # ===========================================
    # Redis Connection
    # ===========================================
    redis_url: str = Field(
        default="redis://redis:6379",
        description="Redis connection string",
    )

    # ===========================================
    # WhatsApp Notifications
    # ===========================================
    whatsapp_token: Optional[str] = Field(
        default=None,
        description="WhatsApp Cloud API access token",
    )

    whatsapp_phone_number_id: Optional[str] = Field(
        default=None,
        description="WhatsApp Business Phone Number ID",
    )

    # Free-form text is only delivered inside the 24-hour service window; every
    # alert since at least 2026-10-19 failed with 131047 while logged as sent.
    whatsapp_alert_template: Optional[str] = Field(
        default="ops_alert_v1",
        description="Approved UTILITY template for alerts; empty disables",
    )

    admin_phone_numbers: str = Field(
        default="918149804558",
        description="Comma-separated admin phone numbers for alerts",
    )

    @property
    def admin_phones_list(self) -> List[str]:
        """Parse admin phone numbers into a list."""
        return [p.strip() for p in self.admin_phone_numbers.split(",") if p.strip()]

    # ===========================================
    # Claude Code CLI Configuration
    # ===========================================
    claude_cli_path: str = Field(
        default="/root/.claude/local/claude",
        description="Path to Claude Code CLI executable",
    )

    claude_work_dir: str = Field(
        default="/opt/carboncraft",
        description="Working directory for Claude Code",
    )

    claude_timeout_seconds: int = Field(
        default=300,
        ge=60,
        le=600,
        description="Claude Code CLI timeout in seconds",
    )

    claude_invocation_cooldown_minutes: int = Field(
        default=30,
        ge=5,
        le=120,
        description="Cooldown between Claude Code invocations for same issue",
    )

    # ===========================================
    # Health Check Targets
    # ===========================================
    backend_url: str = Field(
        default="http://backend:8000",
        description="Backend service URL for health checks",
    )

    website_url: str = Field(
        default="http://website:3000",
        description="Website service URL for health checks",
    )

    dashboard_url: str = Field(
        default="http://dashboard:80",
        description="Dashboard service URL for health checks",
    )

    # ===========================================
    # Resource Thresholds
    # ===========================================
    disk_usage_warning_percent: int = Field(
        default=80,
        ge=50,
        le=95,
        description="Disk usage warning threshold",
    )

    disk_usage_critical_percent: int = Field(
        default=90,
        ge=60,
        le=99,
        description="Disk usage critical threshold",
    )

    memory_usage_warning_percent: int = Field(
        default=85,
        ge=50,
        le=95,
        description="Memory usage warning threshold",
    )

    memory_usage_critical_percent: int = Field(
        default=95,
        ge=60,
        le=99,
        description="Memory usage critical threshold",
    )

    backup_max_age_hours: int = Field(
        default=25,
        ge=1,
        le=168,
        description="Maximum backup age before alerting (hours)",
    )

    # ===========================================
    # Healing Limits
    # ===========================================
    max_restart_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum container restart attempts before escalating",
    )

    restart_cooldown_minutes: int = Field(
        default=5,
        ge=1,
        le=30,
        description="Cooldown between restart attempts (minutes)",
    )

    # ===========================================
    # Alert Rate Limiting
    # ===========================================
    alert_cooldown_minutes: int = Field(
        default=15,
        ge=5,
        le=60,
        description="Cooldown between alerts for same issue (minutes)",
    )

    max_alerts_per_hour: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Maximum alerts per hour to prevent spam",
    )

    # ===========================================
    # Metrics Storage
    # ===========================================
    store_metrics: bool = Field(
        default=True,
        description="Whether to store health metrics for historical analysis",
    )

    metrics_retention_days: int = Field(
        default=30,
        ge=1,
        le=365,
        description="How long to retain metrics data (days)",
    )

    # ===========================================
    # Monitored Containers
    # ===========================================
    monitored_containers: str = Field(
        default="carboncraft_postgres,carboncraft_redis,carboncraft_backend,carboncraft_dashboard,carboncraft_website,carboncraft_caddy",
        description="Comma-separated list of container names to monitor",
    )

    @property
    def containers_list(self) -> List[str]:
        """Parse monitored containers into a list."""
        return [c.strip() for c in self.monitored_containers.split(",") if c.strip()]

    # ===========================================
    # Logging
    # ===========================================
    log_level: str = Field(
        default="INFO",
        description="Logging level (DEBUG, INFO, WARNING, ERROR)",
    )

    log_format: str = Field(
        default="json",
        description="Log format (json or console)",
    )

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level is valid."""
        valid_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        v = v.upper()
        if v not in valid_levels:
            raise ValueError(f"Log level must be one of {valid_levels}")
        return v


# Global settings instance
settings = WatchdogSettings()
