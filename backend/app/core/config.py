"""
CarbonCraft AI System - Configuration Settings

Uses Pydantic Settings for type-safe environment variable loading.
"""

from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ===========================================
    # Database Configuration
    # ===========================================
    database_url: str = Field(
        default="postgresql+asyncpg://user:password@localhost:5432/carboncraft",
        description="PostgreSQL connection string with asyncpg driver",
    )

    # ===========================================
    # Redis Configuration
    # ===========================================
    redis_url: str = Field(
        default="redis://localhost:6379",
        description="Redis connection URL",
    )

    # ===========================================
    # WhatsApp Cloud API (Meta)
    # ===========================================
    whatsapp_token: str = Field(
        default="",
        description="WhatsApp Cloud API permanent access token",
    )
    whatsapp_phone_number_id: str = Field(
        default="",
        description="WhatsApp Business phone number ID",
    )
    whatsapp_verify_token: str = Field(
        default="",
        description="Custom token for webhook verification",
    )
    whatsapp_business_account_id: str = Field(
        default="",
        description="WhatsApp Business Account ID",
    )

    # ===========================================
    # Instagram Messenger API (Meta)
    # ===========================================
    instagram_page_id: str = Field(
        default="",
        description="Instagram page ID",
    )
    instagram_access_token: str = Field(
        default="",
        description="Instagram access token",
    )

    # ===========================================
    # AI APIs
    # ===========================================
    sarvam_api_key: str = Field(
        default="",
        description="Sarvam AI API key for Hindi/Hinglish",
    )
    claude_api_key: str = Field(
        default="",
        description="Anthropic Claude API key for complex queries",
    )
    anthropic_api_key: str = Field(
        default="",
        description="Anthropic API key (alias for claude_api_key)",
    )

    # ===========================================
    # Application Settings
    # ===========================================
    secret_key: str = Field(
        default="change-me-in-production",
        description="Secret key for JWT and encryption",
    )
    debug: bool = Field(
        default=False,
        description="Enable debug mode",
    )
    environment: str = Field(
        default="development",
        description="Current environment (development/staging/production)",
    )
    allowed_origins: str = Field(
        default="http://localhost:3000,http://localhost:5173",
        description="CORS allowed origins (comma-separated)",
    )

    # ===========================================
    # Logging
    # ===========================================
    log_level: str = Field(
        default="INFO",
        description="Logging level",
    )

    # ===========================================
    # Rate Limiting
    # ===========================================
    rate_limit_per_minute: int = Field(
        default=60,
        description="API rate limit per minute",
    )

    # ===========================================
    # Razorpay Payment Gateway
    # ===========================================
    razorpay_key_id: str = Field(
        default="",
        description="Razorpay API Key ID",
    )
    razorpay_key_secret: str = Field(
        default="",
        description="Razorpay API Key Secret",
    )

    # ===========================================
    # Website API
    # ===========================================
    website_api_key: str = Field(
        default="",
        description="API key for website (carboncraft.in) requests",
    )

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def validate_allowed_origins(cls, v: str) -> str:
        """Ensure allowed_origins is a string."""
        if isinstance(v, list):
            return ",".join(v)
        return v

    @property
    def allowed_origins_list(self) -> List[str]:
        """Return allowed origins as a list including website domains."""
        # Base origins from environment
        origins = [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

        # Always include website domains
        website_origins = [
            "https://carboncraft.in",
            "https://www.carboncraft.in",
            "https://dashboard.carboncraft.in",
        ]

        # Add development origins
        if self.is_development:
            origins.extend([
                "http://localhost:3000",
                "http://localhost:5173",
                "http://127.0.0.1:3000",
                "http://127.0.0.1:5173",
            ])

        # Combine and deduplicate
        all_origins = list(set(origins + website_origins))
        return all_origins

    @property
    def is_production(self) -> bool:
        """Check if running in production."""
        return self.environment.lower() == "production"

    @property
    def is_development(self) -> bool:
        """Check if running in development."""
        return self.environment.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    """
    Get cached settings instance.

    Uses lru_cache to ensure settings are only loaded once.
    """
    return Settings()


# Create a global settings instance for easy import
settings = get_settings()
