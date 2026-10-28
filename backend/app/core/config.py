"""
CarbonCraft AI System - Configuration Settings

Uses Pydantic Settings for type-safe environment variable loading.
Implements strict validation with NO silent defaults for critical values.

IMPORTANT: This module follows the NO PATCH FIX rule:
- No fallback values for security-critical configuration
- Fail fast and loud if configuration is invalid
- Clear error messages showing exactly what's missing
"""

from decimal import Decimal
from functools import lru_cache
from typing import List, Optional
import os
import re
import warnings

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# ===========================================
# Configuration Exceptions
# ===========================================
class ConfigurationError(Exception):
    """
    Raised when required configuration is missing or invalid.

    This exception should cause the application to fail fast at startup,
    NOT be silently caught and ignored.
    """

    def __init__(self, message: str, missing_vars: Optional[List[str]] = None, invalid_vars: Optional[dict] = None):
        self.message = message
        self.missing_vars = missing_vars or []
        self.invalid_vars = invalid_vars or {}
        super().__init__(self._format_message())

    def _format_message(self) -> str:
        parts = [self.message]

        if self.missing_vars:
            parts.append("\n\nMissing required environment variables:")
            for var in self.missing_vars:
                parts.append(f"  - {var}")

        if self.invalid_vars:
            parts.append("\n\nInvalid environment variables:")
            for var, reason in self.invalid_vars.items():
                parts.append(f"  - {var}: {reason}")

        parts.append("\n\nPlease set these variables in your .env file or environment.")
        return "\n".join(parts)


# ===========================================
# Insecure Default Values (FORBIDDEN in production)
# ===========================================
INSECURE_SECRET_KEYS = {
    "change-me-in-production",
    "changeme",
    "secret",
    "your_super_secret_key_change_in_production",
    "your-secret-key",
    "dev-secret",
    "development-secret",
    "",
}

PLACEHOLDER_VALUES = {
    "your_whatsapp_token",
    "your_whatsapp_permanent_token",
    "your_phone_number_id",
    "your_custom_verify_token",
    "your_business_account_id",
    "your_claude_api_key",
    "",
}


class Settings(BaseSettings):
    uae_checkout_enabled: bool = False
    uae_checkout_price_aed: Decimal = Decimal("349")

    """
    Application settings loaded from environment variables.

    CRITICAL: No silent defaults for security-sensitive values.
    The application will FAIL TO START if required variables are not set.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ===========================================
    # Environment (REQUIRED - determines validation rules)
    # ===========================================
    environment: str = Field(
        default="development",
        description="Current environment (development/staging/production)",
    )

    # ===========================================
    # Database Configuration (REQUIRED)
    # ===========================================
    database_url: str = Field(
        default="",  # No default - must be explicitly set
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
    # WhatsApp Cloud API (REQUIRED for core functionality)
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
    whatsapp_app_secret: str = Field(
        default="",
        description="Meta App Secret used to verify X-Hub-Signature-256 webhook signatures",
    )

    # ===========================================
    # Instagram Messenger API (Optional)
    # ===========================================
    instagram_page_id: str = Field(
        default="",
        description="Instagram account/page ID (fallback when a channel has none)",
    )
    instagram_access_token: str = Field(
        default="",
        description="Instagram access token (fallback when a channel has none)",
    )
    instagram_verify_token: str = Field(
        default="",
        description="Instagram webhook verify token (falls back to whatsapp_verify_token if empty)",
    )
    instagram_app_secret: str = Field(
        default="",
        description="Instagram (Chat_Bot-IG) app secret for webhook signature verification; "
        "falls back to whatsapp_app_secret if empty",
    )
    instagram_api_base: str = Field(
        default="https://graph.instagram.com/v21.0",
        description="Base URL for the Instagram messaging Graph API",
    )
    public_base_url: str = Field(
        default="https://api-dashboard.carboncraft.in",
        description="Public base URL of this backend (serves /uploads); used to give "
        "Instagram a publicly-fetchable URL for outbound media",
    )

    # ===========================================
    # Application Settings (REQUIRED)
    # ===========================================
    secret_key: str = Field(
        default="",  # No default - must be explicitly set
        description="Secret key for JWT and encryption (min 32 characters)",
    )
    debug: bool = Field(
        default=False,
        description="Enable debug mode",
    )
    ws_backplane_enabled: bool = Field(
        default=False,
        description="Route WebSocket fan-out through the Redis pub/sub backplane "
                    "(REQUIRED before running >1 uvicorn worker; safe at 1 worker).",
    )
    webhook_queue_enabled: bool = Field(
        default=False,
        description="Process inbound webhooks via the arq queue + queue-worker "
                    "instead of in-process BackgroundTasks (off = in-process fallback).",
    )
    ig_whatsapp_redirect_enabled: bool = Field(
        default=True,
        description="After a new Instagram DM, auto-send the 'Contact us on WhatsApp' "
                    "redirect card to the customer (deferred via the arq queue). Applies "
                    "to brands with a configured WhatsApp number (CarbonCraft, MetalExpress). "
                    "The greeting/catalogue first-touch is unaffected.",
    )
    ig_whatsapp_redirect_delay_seconds: int = Field(
        default=300,
        description="Delay before the Instagram->WhatsApp redirect card is sent, so the "
                    "customer can browse the greeting/catalogue first (default 5 min).",
    )
    ig_whatsapp_redirect_cooldown_seconds: int = Field(
        default=86400,
        description="Minimum seconds between redirect sends to the same conversation "
                    "(once per session; mirrors the 24h greeting cooldown).",
    )
    card_details_request_delay_seconds: int = Field(
        default=600,
        description="Delay before the 'card_details_request' WhatsApp template is sent "
                    "after a self-transfer order — long enough for on-site fillers to "
                    "finish first; only sent if details are still missing (default 10 min).",
    )
    allowed_origins: str = Field(
        default="",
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
    # Razorpay Payment Gateway (Optional)
    # ===========================================
    razorpay_key_id: str = Field(
        default="",
        description="Razorpay API Key ID",
    )
    razorpay_key_secret: str = Field(
        default="",
        description="Razorpay API Key Secret",
    )
    razorpay_webhook_secret: str = Field(
        default="",
        description="Razorpay webhook signing secret (set in Razorpay Dashboard → Webhooks)",
    )

    # ===========================================
    # WhatsApp Razorpay Payment Configuration
    # ===========================================
    whatsapp_payment_config_name: str = Field(
        default="",
        description="WhatsApp payment configuration name from Meta Business Manager (e.g., 'Razorpay_payment')",
    )
    whatsapp_razorpay_account_id: str = Field(
        default="",
        description="Razorpay Payment Gateway MID from WhatsApp Payment Configuration (e.g., 'acc_HYhfAR6wNLAaOL')",
    )
    whatsapp_payment_mcc: str = Field(
        default="5970",
        description="Merchant Category Code for payment processing",
    )
    whatsapp_payment_image_url: str = Field(
        default="",
        description="Default product image URL for payment messages",
    )

    # ===========================================
    # Shiprocket Shipping (Optional)
    # ===========================================
    shiprocket_email: str = Field(
        default="",
        description="Shiprocket login email",
    )
    shiprocket_password: str = Field(
        default="",
        description="Shiprocket login password",
    )
    shiprocket_pickup_location: str = Field(
        default="work",
        description="Default pickup location name in Shiprocket (legacy website form; "
        "per-brand pickup now lives on Brand.shiprocket_pickup_location)",
    )
    shiprocket_webhook_secret: str = Field(
        default="",
        description="Shiprocket tracking-webhook shared secret; validated against the "
        "inbound 'x-api-key' header (set the same value in Shiprocket Settings -> API -> Webhooks)",
    )
    # Forward collections default off; explicit activation uses a prospective cutoff.
    sr_forward_pickup_enabled: bool = False
    sr_forward_pickup_notifications_enabled: bool = False
    sr_forward_pickup_trial_enabled: bool = False
    sr_forward_pickup_production_since: str = ""
    sr_forward_pickup_pilot_order_id: str = ""
    sr_forward_pickup_existing_order_id: str = ""
    sr_me_forward_pickup_enabled: bool = False
    sr_me_forward_pickup_notifications_enabled: bool = False
    sr_me_forward_pickup_production_since: str = ""
    sr_me_forward_pickup_existing_order_id: str = ""
    sr_pickup_broker_url: str = ""
    sr_pickup_broker_token: str = ""

    # Direct DTDC: opt-in, outward only. No production activation on deploy by default.
    dtdc_enabled: bool = False
    dtdc_api_key: str = ""
    dtdc_customer_code: str = "PO4362"
    dtdc_brand_slug: str = "carboncraft"
    dtdc_public_url: str = "https://carboncraft.in"
    dtdc_cod_enabled: bool = False
    dtdc_origin_name: str = "CarbonCraft"
    dtdc_origin_phone: str = "8087549593"
    dtdc_origin_address: str = "Flat No. 203, B Wing, GeetaGokulam, Nandur Naka Rd"
    dtdc_origin_address_2: str = "Sri Ram Nagar, Konark Nagar"
    dtdc_origin_pincode: str = "422003"
    dtdc_origin_city: str = "Nashik"
    dtdc_origin_state: str = "Maharashtra"
    # Office print bridge (prints shipping labels on the office printer)
    print_bridge_token: str = Field(
        default="",
        description="Shared secret for the office print bridge; validated against the bridge's "
        "'x-api-key' header. Generate with: python -c \"import secrets;print(secrets.token_urlsafe(32))\"",
    )
    print_bridge_online_window_seconds: int = Field(
        default=45,
        description="The print bridge is shown offline if it hasn't polled within this many seconds",
    )
    # Ads engine bridge (/opt/carboncraft-ads pushes readable Meta ad names in)
    ads_bridge_token: str = Field(
        default="",
        description="Shared secret for the ads engine's label push to POST /api/v1/ads/labels; "
        "validated against the 'Authorization: Bearer ...' header. Unset = endpoint refuses "
        "every request (fail-closed). Generate with: python -c \"import secrets;print(secrets.token_urlsafe(32))\"",
    )
    # Auto WhatsApp "order shipped — track here" notification (off until templates approved)
    shipment_tracking_whatsapp_enabled: bool = Field(
        default=False,
        description="When a shipment is created (AWB assigned), auto-send the customer a "
        "WhatsApp tracking template via the order's brand channel",
    )
    shipment_tracking_template_name: str = Field(
        default="order_shipped_tracking",
        description="Approved WhatsApp template name used for the shipment tracking notification",
    )
    shipment_tracking_url_base: str = Field(
        default="https://shiprocket.co/tracking/",
        description="Base tracking URL (the AWB is appended); must match the template's URL-button base",
    )
    whatsapp_business_account_id_metalexpress: str = Field(
        default="",
        description="MetalExpress WhatsApp Business Account ID — only used to CREATE message "
        "templates on the ME WABA (sending routes by the channel's phone_number_id/token)",
    )

    # ===========================================
    # Website API
    # ===========================================
    website_api_key: str = Field(
        default="",
        description="API key for the CarbonCraft website (carboncraft.in) requests",
    )
    metalexpress_website_api_key: str = Field(
        default="",
        description="API key for the MetalExpress website (metalexpress.in) requests",
    )

    # ===========================================
    # Email (SMTP) — order confirmations
    # ===========================================
    smtp_host: str = Field(default="", description="SMTP server host")
    smtp_port: int = Field(default=587, description="SMTP server port")
    smtp_user: str = Field(default="", description="SMTP username")
    smtp_password: str = Field(default="", description="SMTP password")
    smtp_from: str = Field(
        default="",
        description="Default From address for outbound email, e.g. 'CarbonCraft <noreply@carboncraft.in>'",
    )
    smtp_use_tls: bool = Field(default=True, description="Use STARTTLS for SMTP")

    # ===========================================
    # Alert Service Configuration
    # ===========================================
    admin_email: str = Field(
        default="",
        description="Admin email for critical alerts",
    )
    slack_webhook_url: str = Field(
        default="",
        description="Slack webhook URL for team notifications",
    )
    smtp_host: str = Field(
        default="",
        description="SMTP server hostname",
    )
    smtp_port: str = Field(
        default="587",
        description="SMTP server port",
    )
    smtp_username: str = Field(
        default="",
        description="SMTP username",
    )
    smtp_password: str = Field(
        default="",
        description="SMTP password",
    )
    smtp_from_email: str = Field(
        default="alerts@carboncraft.in",
        description="Email address to send alerts from",
    )

    # ===========================================
    # Validators
    # ===========================================
    @field_validator("allowed_origins", mode="before")
    @classmethod
    def validate_allowed_origins(cls, v: str) -> str:
        """Ensure allowed_origins is a string."""
        if isinstance(v, list):
            return ",".join(v)
        return v or ""

    @field_validator("environment", mode="before")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        """Validate environment is one of the allowed values."""
        valid_environments = {"development", "staging", "production"}
        v_lower = (v or "development").lower()
        if v_lower not in valid_environments:
            raise ValueError(f"environment must be one of: {valid_environments}")
        return v_lower

    @field_validator("database_url", mode="before")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        """Validate database URL format."""
        if not v:
            return v

        # Must start with postgresql
        if not v.startswith(("postgresql://", "postgresql+asyncpg://")):
            raise ValueError("database_url must start with 'postgresql://' or 'postgresql+asyncpg://'")

        return v

    @field_validator("secret_key", mode="before")
    @classmethod
    def validate_secret_key_format(cls, v: str) -> str:
        """Basic format validation for secret key."""
        # Actual security validation happens in model_validator based on environment
        return v or ""

    # ===========================================
    # Model-level validation (runs after all field validators)
    # ===========================================
    @model_validator(mode="after")
    def validate_configuration(self) -> "Settings":
        """
        Comprehensive validation based on environment.

        Development: Warnings for missing config, but allows startup
        Staging/Production: STRICT validation, fails on any missing required config
        """
        missing_vars = []
        invalid_vars = {}

        # ===== ALWAYS REQUIRED (all environments) =====

        # Database URL is always required
        if not self.database_url:
            missing_vars.append("DATABASE_URL")
        elif "localhost" in self.database_url and self.is_production:
            invalid_vars["DATABASE_URL"] = "Cannot use localhost in production"

        # Secret key is always required
        if not self.secret_key:
            missing_vars.append("SECRET_KEY")
        elif self.secret_key.lower() in INSECURE_SECRET_KEYS:
            if self.is_production or self.is_staging:
                invalid_vars["SECRET_KEY"] = "Insecure default value not allowed in production/staging"
        elif len(self.secret_key) < 32:
            if self.is_production or self.is_staging:
                invalid_vars["SECRET_KEY"] = f"Must be at least 32 characters (current: {len(self.secret_key)})"

        # ===== PRODUCTION/STAGING REQUIRED =====
        if self.is_production or self.is_staging:
            # WhatsApp configuration required for core functionality
            if not self.whatsapp_token or self.whatsapp_token in PLACEHOLDER_VALUES:
                missing_vars.append("WHATSAPP_TOKEN")

            if not self.whatsapp_phone_number_id or self.whatsapp_phone_number_id in PLACEHOLDER_VALUES:
                missing_vars.append("WHATSAPP_PHONE_NUMBER_ID")

            if not self.whatsapp_verify_token or self.whatsapp_verify_token in PLACEHOLDER_VALUES:
                missing_vars.append("WHATSAPP_VERIFY_TOKEN")

            # App secret required to verify inbound webhook signatures (anti-forgery)
            if not self.whatsapp_app_secret or self.whatsapp_app_secret in PLACEHOLDER_VALUES:
                missing_vars.append("WHATSAPP_APP_SECRET")

            # CORS origins required in production
            if not self.allowed_origins:
                missing_vars.append("ALLOWED_ORIGINS")
            elif "localhost" in self.allowed_origins:
                invalid_vars["ALLOWED_ORIGINS"] = "Should not include localhost in production"

        # ===== DEVELOPMENT VALIDATION =====
        if self.is_development:
            # Provide helpful defaults for development, but still validate database
            if not self.database_url:
                # This is still required even in development
                missing_vars.append("DATABASE_URL (required even in development)")

        # ===== RAISE ERROR IF VALIDATION FAILED =====
        if missing_vars or invalid_vars:
            raise ConfigurationError(
                f"Configuration validation failed for environment: {self.environment.upper()}",
                missing_vars=missing_vars,
                invalid_vars=invalid_vars,
            )

        return self

    # ===========================================
    # Properties
    # ===========================================
    @property
    def allowed_origins_list(self) -> List[str]:
        """Return allowed origins as a list including website domains."""
        # Base origins from environment
        origins = [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

        # Always include website domains in non-development
        if not self.is_development:
            website_origins = [
                "https://carboncraft.in",
                "https://www.carboncraft.in",
                "https://dashboard.carboncraft.in",
            ]
            origins.extend(website_origins)

        # Add development origins ONLY in development mode
        if self.is_development:
            dev_origins = [
                "http://localhost:3000",
                "http://localhost:5173",
                "http://127.0.0.1:3000",
                "http://127.0.0.1:5173",
            ]
            origins.extend(dev_origins)

        # Combine and deduplicate
        return list(set(origins))

    @property
    def is_production(self) -> bool:
        """Check if running in production."""
        return self.environment.lower() == "production"

    @property
    def is_staging(self) -> bool:
        """Check if running in staging."""
        return self.environment.lower() == "staging"

    @property
    def is_development(self) -> bool:
        """Check if running in development."""
        return self.environment.lower() == "development"

    def get_redacted_summary(self) -> dict:
        """
        Return a summary of configuration with sensitive values redacted.
        Useful for logging configuration at startup.
        """
        def redact(value: str, show_chars: int = 4) -> str:
            if not value:
                return "(not set)"
            if len(value) <= show_chars * 2:
                return "***"
            return f"{value[:show_chars]}...{value[-show_chars:]}"

        return {
            "environment": self.environment,
            "debug": self.debug,
            "database_url": redact(self.database_url, 10),
            "redis_url": redact(self.redis_url, 10),
            "whatsapp_token": redact(self.whatsapp_token),
            "whatsapp_phone_number_id": redact(self.whatsapp_phone_number_id),
            "whatsapp_verify_token": "(set)" if self.whatsapp_verify_token else "(not set)",
            "whatsapp_app_secret": "(set)" if self.whatsapp_app_secret else "(not set)",
            "allowed_origins_count": len(self.allowed_origins_list),
            "secret_key_length": len(self.secret_key),
        }


@lru_cache
def get_settings() -> Settings:
    """
    Get cached settings instance.

    Uses lru_cache to ensure settings are only loaded once.
    Raises ConfigurationError if configuration is invalid.
    """
    return Settings()


def validate_settings_or_exit() -> Settings:
    """
    Validate settings and return them, or exit with clear error message.

    This should be called at application startup to ensure configuration
    is valid before the application starts serving requests.
    """
    try:
        return get_settings()
    except ConfigurationError as e:
        # Print to stderr for visibility in logs
        import sys
        print(f"\n{'='*60}", file=sys.stderr)
        print("CONFIGURATION ERROR - APPLICATION CANNOT START", file=sys.stderr)
        print(f"{'='*60}", file=sys.stderr)
        print(str(e), file=sys.stderr)
        print(f"{'='*60}\n", file=sys.stderr)
        sys.exit(1)


# Create a global settings instance for easy import
# This will raise ConfigurationError if configuration is invalid
settings = get_settings()
