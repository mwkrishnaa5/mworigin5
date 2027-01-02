from functools import lru_cache
import ipaddress
from urllib.parse import urlparse

from cryptography.fernet import Fernet
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Mworigin"
    environment: str = "development"
    debug: bool = True
    api_prefix: str = "/api/v1"

    secret_key: str = "dev-only-change-me-in-production-please"
    access_token_minutes: int = 60 * 24 * 7
    cookie_name: str = "mw_access"
    csrf_cookie_name: str = "mw_csrf"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"

    database_url: str = "sqlite:///./minuteway.db"
    redis_url: str = ""

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    upload_dir: str = "./uploads"
    max_upload_bytes: int = 5 * 1024 * 1024
    public_base_url: str = "http://localhost:8000"
    creator_frontend_url: str = "http://localhost:5173"
    creator_media_dir: str = "./creator_media"
    creator_media_max_bytes: int = 100 * 1024 * 1024
    creator_media_bucket: str = ""
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_redirect_uri: str = ""
    meta_graph_version: str = ""
    meta_oauth_scopes: str = "instagram_business_basic,instagram_business_manage_insights,instagram_business_manage_messages"
    meta_token_kms_key_id: str = ""
    meta_webhook_verify_token: str = ""

    s3_bucket: str = ""
    s3_private_bucket: str = ""
    s3_endpoint: str = ""
    s3_region: str = "ap-south-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    storage_diagnostic_token: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@minuteway.local"
    gst_provider_name: str = ""
    gst_provider_url: str = ""
    gst_provider_api_key: str = ""
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_graph_version: str = "v22.0"
    shiprocket_email: str = ""
    shiprocket_password: str = ""
    shiprocket_base_url: str = "https://apiv2.shiprocket.in/v1/external"
    delhivery_api_token: str = ""
    delhivery_base_url: str = "https://track.delhivery.com"
    delhivery_webhook_secret: str = ""
    business_data_encryption_key: str = ""
    sms_provider_url: str = ""
    sms_provider_token: str = ""
    clamav_host: str = ""
    clamav_port: int = 3310

    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = 10
    rate_limit_enquiry_per_hour: int = 20
    trusted_proxy_cidrs: str = ""
    test_store_log_requests_per_minute: int = 30
    require_external_order_signature: bool = False
    external_order_event_max_age_seconds: int = 300
    queue_max_attempts: int = 5
    seed_on_startup: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.environment.strip().lower() not in {"prod", "production"}:
            return self

        errors: list[str] = []
        if self.debug:
            errors.append("DEBUG must be false")
        if len(self.secret_key) < 32 or self.secret_key.startswith(
            ("dev-only-", "change-me", "replace-with")
        ):
            errors.append("SECRET_KEY must be a non-placeholder value of at least 32 characters")
        if not self.cookie_secure:
            errors.append("COOKIE_SECURE must be true")

        public_url = urlparse(self.public_base_url)
        if (
            public_url.scheme != "https"
            or not public_url.hostname
            or public_url.username
            or public_url.password
            or public_url.query
            or public_url.fragment
            or public_url.path not in {"", "/"}
        ):
            errors.append("PUBLIC_BASE_URL must be an HTTPS URL")
        elif public_url.hostname in {"localhost", "127.0.0.1", "::1"}:
            errors.append("PUBLIC_BASE_URL must not point to localhost")

        if not self.database_url.startswith(("postgresql://", "postgresql+")):
            errors.append("DATABASE_URL must use PostgreSQL in production")
        if not self.redis_url:
            errors.append("REDIS_URL is required for shared production rate limits")
        elif not self.redis_url.startswith(("redis://", "rediss://")):
            errors.append("REDIS_URL must use redis:// or rediss://")

        origins = self.cors_origin_list
        if not origins or any(
            urlparse(origin).scheme != "https"
            or not urlparse(origin).hostname
            or urlparse(origin).username
            or urlparse(origin).password
            or urlparse(origin).path not in {"", "/"}
            or urlparse(origin).query
            or urlparse(origin).fragment
            for origin in origins
        ):
            errors.append("CORS_ORIGINS must contain only HTTPS origins")
        if not self.trusted_proxy_networks:
            errors.append("TRUSTED_PROXY_CIDRS must identify the trusted reverse proxies")
        if not self.business_data_encryption_key:
            errors.append("BUSINESS_DATA_ENCRYPTION_KEY is required for verification data")
        else:
            try:
                Fernet(self.business_data_encryption_key.encode())
            except (TypeError, ValueError):
                errors.append("BUSINESS_DATA_ENCRYPTION_KEY must be a valid Fernet key")
        if not self.smtp_host:
            errors.append("SMTP_HOST is required for email verification")
        if not (self.sms_provider_url and self.sms_provider_token):
            errors.append("SMS_PROVIDER_URL and SMS_PROVIDER_TOKEN are required for phone verification")
        if not self.clamav_host:
            errors.append("CLAMAV_HOST is required for verification document scanning")
        for label, value in (
            ("GST_PROVIDER_URL", self.gst_provider_url),
            ("SMS_PROVIDER_URL", self.sms_provider_url),
        ):
            if value:
                parsed = urlparse(value)
                if (
                    parsed.scheme != "https"
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or parsed.fragment
                ):
                    errors.append(f"{label} must be a credential-free HTTPS URL")

        if errors:
            raise ValueError("Invalid production configuration: " + "; ".join(errors))
        return self

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def valid_trusted_proxy_cidrs(cls, value: str) -> str:
        try:
            for item in value.split(","):
                if item.strip():
                    ipaddress.ip_network(item.strip(), strict=False)
        except ValueError as exc:
            raise ValueError("TRUSTED_PROXY_CIDRS must contain valid IP networks") from exc
        return value

    @property
    def trusted_proxy_networks(self) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        return tuple(
            ipaddress.ip_network(item.strip(), strict=False)
            for item in self.trusted_proxy_cidrs.split(",")
            if item.strip()
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
