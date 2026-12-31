import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core.config import Settings


def production_settings(**overrides):
    values = {
        "environment": "production",
        "debug": False,
        "secret_key": "test-production-key-with-more-than-32-characters",
        "cookie_secure": True,
        "public_base_url": "https://api.example.test",
        "database_url": "postgresql+psycopg://user:pass@db.example.test/minuteway",
        "redis_url": "redis://redis.example.test:6379/0",
        "cors_origins": "https://shop.example.test",
        "trusted_proxy_cidrs": "172.31.240.2/32,172.31.240.3/32",
        "business_data_encryption_key": Fernet.generate_key().decode(),
        "smtp_host": "smtp.example.test",
        "sms_provider_url": "https://sms.example.test/send",
        "sms_provider_token": "test-sms-token",
        "clamav_host": "clamav",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_production_settings_accept_secure_configuration():
    settings = production_settings()

    assert settings.environment == "production"
    assert settings.cookie_secure is True


@pytest.mark.parametrize(
    ("override", "expected_error"),
    [
        ({"debug": True}, "DEBUG must be false"),
        ({"secret_key": "change-me-this-is-not-a-secret-key"}, "SECRET_KEY must be a non-placeholder"),
        ({"cookie_secure": False}, "COOKIE_SECURE must be true"),
        ({"public_base_url": "http://localhost:8000"}, "PUBLIC_BASE_URL must be an HTTPS URL"),
        ({"database_url": "sqlite:///./minuteway.db"}, "DATABASE_URL must use PostgreSQL"),
        ({"redis_url": ""}, "REDIS_URL is required"),
        ({"redis_url": "http://redis.example.test"}, "REDIS_URL must use redis://"),
        ({"cors_origins": "http://shop.example.test"}, "CORS_ORIGINS must contain only HTTPS origins"),
        ({"cors_origins": "https://shop.example.test/path"}, "CORS_ORIGINS must contain only HTTPS origins"),
        ({"trusted_proxy_cidrs": ""}, "TRUSTED_PROXY_CIDRS must identify"),
    ],
)
def test_production_settings_reject_unsafe_configuration(override, expected_error):
    with pytest.raises(ValidationError, match=expected_error):
        production_settings(**override)
