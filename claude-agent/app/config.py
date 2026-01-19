"""Configuration settings for Claude Agent service."""

from pydantic_settings import BaseSettings
from pydantic import Field
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings with validation."""

    # Claude CLI Configuration (uses Claude Max subscription - no API key needed)
    claude_model: str = Field(default="sonnet", description="Claude model to use")
    mcp_config_path: str = Field(default="/app/mcp_config.json", description="Path to MCP config file")

    # Optional: Legacy API key (not required for CLI mode)
    anthropic_api_key: str = Field(default="", description="Anthropic API key (optional, for fallback)")

    # Database (read-only access)
    database_url: str = Field(..., description="PostgreSQL connection URL")

    # Redis for session management
    redis_url: str = Field(default="redis://redis:6379", description="Redis connection URL")

    # Backend communication
    backend_url: str = Field(default="http://backend:8000", description="Backend API URL")
    internal_api_key: str = Field(..., description="API key for inter-service auth")

    # Session management
    session_idle_timeout_minutes: int = Field(default=30, description="Kill sessions idle for this long")
    max_concurrent_sessions: int = Field(default=50, description="Max active sessions")
    message_batch_wait_ms: int = Field(default=3000, description="Wait time for message batching")
    cleanup_interval_seconds: int = Field(default=60, description="How often to check for idle sessions")

    # Logging
    log_level: str = Field(default="INFO", description="Logging level")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


settings = get_settings()
