import base64
import binascii
import re
import tempfile
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sentry_sdk.utils import BadDsn, Dsn

from app.providers.pricing import IMAGE_PRICES, PRICES

# scheme://host[:port] with nothing after it: no path, trailing slash, query or wildcard.
ORIGIN_RE = re.compile(r"https?://[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*(:\d{1,5})?")
# An HTTP header value with no whitespace: a stray newline would fail every request unsent.
HEADER_TOKEN_RE = re.compile(r"[\x21-\x7e]+")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}  # urlsplit hostnames, no brackets

# Daily hard caps per workspace (FR-L3); every cap is between 1 and CAP_MAX.
CAP_POSTS_DEFAULT = 50
CAP_RENDERS_DEFAULT = 20
CAP_REQUESTS_DEFAULT = 1000
CAP_MAX = 100000
# The most a workspace may spend on providers in a UTC month (FR-L3); its own budget only lowers it.
CAP_BUDGET_DEFAULT = Decimal(50)


class ConfigError(Exception):
    """Bad environment configuration. The message names env vars, never their values."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://automarketer:automarketer@localhost:5432/automarketer"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    providers: Literal["fake", "real"] = "fake"
    cors_origins: list[str] = ["http://localhost:5111"]
    storage_backend: Literal["local", "s3"] = "local"
    # A temp dir: nothing assumes local disk outside temp dirs (NFR-P4).
    storage_local_root: Path = Path(tempfile.gettempdir()) / "automarketer-storage"
    storage_signing_key: SecretStr | None = Field(None, min_length=32, validate_default=True)
    public_api_url: str = Field("http://localhost:5110", validate_default=True)
    app_link_domain: str | None = None  # the short-link origin (FR-I7); PUBLIC_API_URL when unset
    s3_bucket: str = Field("", validate_default=True)
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    openai_api_key: SecretStr | None = Field(None, validate_default=True)
    text_provider: Literal["openai"] = "openai"
    text_model: str = "gpt-6-luna"
    text_fallback_provider: Literal["openai"] | None = None
    text_fallback_model: str | None = Field(None, validate_default=True)
    image_model: str = "gpt-image-2.6-flare"
    # Open-Meteo's commercial plan (FR-D6); without it a real calendar has no weather.
    weather_api_key: SecretStr | None = None
    sentry_dsn: SecretStr | None = None
    # Traces (NFR-O2) go to {this}/v1/traces; unset means none are recorded.
    otel_exporter_otlp_endpoint: str | None = None
    metrics_token: SecretStr | None = Field(None, min_length=32)
    # Photo request email (FR-N1); PROVIDERS=fake ignores everything here but PUBLIC_WEB_URL.
    public_web_url: str = "http://localhost:5111"
    email_from: str | None = Field(None, validate_default=True)
    smtp_host: str | None = Field(None, validate_default=True)
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    # Signs the approval email's one-tap links (FR-G7); api and worker share it. With
    # PROVIDERS=fake and unset, app/services/approval/links.py uses a fixed development key.
    approval_link_key: SecretStr | None = Field(None, min_length=32, validate_default=True)
    # Publishing (FR-H8, NFR-S6): all required with PROVIDERS=real, format-checked whenever set.
    token_encryption_key: SecretStr | None = Field(None, validate_default=True)
    aggregator_api_url: str | None = Field(None, validate_default=True)
    aggregator_api_key: SecretStr | None = Field(None, validate_default=True)
    aggregator_domain: str | None = Field(None, validate_default=True)
    aggregator_private_key: SecretStr | None = Field(None, validate_default=True)
    cap_posts_per_day: int = Field(CAP_POSTS_DEFAULT, ge=1, le=CAP_MAX)
    cap_renders_per_day: int = Field(CAP_RENDERS_DEFAULT, ge=1, le=CAP_MAX)
    cap_requests_per_day: int = Field(CAP_REQUESTS_DEFAULT, ge=1, le=CAP_MAX)
    cap_budget_usd_per_month: Decimal = Field(
        CAP_BUDGET_DEFAULT, ge=1, le=CAP_MAX, decimal_places=2
    )

    @field_validator("email_from", "smtp_host")
    @classmethod
    def _smtp_for_real(cls, value: str | None, info: ValidationInfo) -> str | None:
        if info.data.get("providers") == "real" and not value:
            raise ValueError("is required when PROVIDERS is real")
        return value

    @field_validator("approval_link_key")
    @classmethod
    def _link_key_for_real(cls, value: SecretStr | None, info: ValidationInfo) -> SecretStr | None:
        if info.data.get("providers") == "real" and not value:
            raise ValueError("is required when PROVIDERS is real")
        return value

    @field_validator(
        "token_encryption_key",
        "aggregator_api_url",
        "aggregator_api_key",
        "aggregator_domain",
        "aggregator_private_key",
    )
    @classmethod
    def _aggregator_for_real(
        cls, value: str | SecretStr | None, info: ValidationInfo
    ) -> str | SecretStr | None:
        if info.data.get("providers") == "real" and not value:
            raise ValueError("is required when PROVIDERS is real")
        return value

    @field_validator("token_encryption_key")
    @classmethod
    def _key_is_32_bytes(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return value
        try:
            key = base64.b64decode(value.get_secret_value(), validate=True)
        except (binascii.Error, ValueError):
            key = b""
        if len(key) != 32:
            raise ValueError("must be 32 bytes, base64-encoded")
        return value

    @field_validator("aggregator_api_key")
    @classmethod
    def _header_safe(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not HEADER_TOKEN_RE.fullmatch(value.get_secret_value()):
            raise ValueError("must be printable ASCII with no spaces or line breaks")
        return value

    @field_validator("aggregator_api_url")
    @classmethod
    def _https_origin(cls, value: str | None) -> str | None:
        if value is not None and not (value.startswith("https://") and ORIGIN_RE.fullmatch(value)):
            raise ValueError("must be https://host[:port], with no path or trailing slash")
        return value

    # The aggregator fetches media from signed URLs that the worker and the API both sign.
    @field_validator("storage_signing_key")
    @classmethod
    def _signing_key_for_real(
        cls, value: SecretStr | None, info: ValidationInfo
    ) -> SecretStr | None:
        local_real = info.data.get("providers") == "real" and (
            info.data.get("storage_backend") == "local"
        )
        if local_real and value is None:
            raise ValueError("is required when PROVIDERS is real and STORAGE_BACKEND is local")
        return value

    @field_validator("database_url")
    @classmethod
    def _asyncpg_scheme(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("must use the postgresql+asyncpg:// scheme")
        return value

    @field_validator("cors_origins")
    @classmethod
    def _exact_origins(cls, value: list[str]) -> list[str]:
        if not all(ORIGIN_RE.fullmatch(origin) for origin in value):
            raise ValueError(
                "every entry must be an exact origin, http(s)://host[:port], "
                'with no path, trailing slash or "*"'
            )
        return value

    @field_validator("public_api_url", "public_web_url", "app_link_domain")
    @classmethod
    def _exact_public_origin(cls, value: str | None) -> str | None:
        if value is not None and not ORIGIN_RE.fullmatch(value):
            raise ValueError("must be http(s)://host[:port], with no path or trailing slash")
        return value

    @field_validator("public_api_url")
    @classmethod
    def _public_for_real(cls, value: str, info: ValidationInfo) -> str:
        local_real = info.data.get("providers") == "real" and (
            info.data.get("storage_backend") == "local"
        )
        url = urlsplit(value)
        if local_real and (url.scheme != "https" or url.hostname in LOCAL_HOSTS):
            raise ValueError(
                "must be a public https origin when PROVIDERS is real and STORAGE_BACKEND is local"
            )
        return value

    # A field validator, not a model validator, so the ConfigError line names S3_BUCKET.
    @field_validator("s3_bucket")
    @classmethod
    def _bucket_for_s3(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("storage_backend") == "s3" and not value:
            raise ValueError("is required when STORAGE_BACKEND is s3")
        return value

    @field_validator("openai_api_key")
    @classmethod
    def _key_for_real(cls, value: SecretStr | None, info: ValidationInfo) -> SecretStr | None:
        if info.data.get("providers") == "real" and not value:
            raise ValueError("is required when PROVIDERS is real")
        return value

    # Each check is skipped when the provider is missing from info.data: it failed on its own line.
    @field_validator("text_model")
    @classmethod
    def _priced_model(cls, value: str, info: ValidationInfo) -> str:
        if "text_provider" in info.data and (info.data["text_provider"], value) not in PRICES:
            raise ValueError("is not priced for TEXT_PROVIDER in app/providers/pricing.py")
        return value

    @field_validator("text_fallback_model")
    @classmethod
    def _fallback_model(cls, value: str | None, info: ValidationInfo) -> str | None:
        if "text_fallback_provider" not in info.data:
            return value
        provider = info.data["text_fallback_provider"]
        if provider is None and value is not None:
            raise ValueError("needs TEXT_FALLBACK_PROVIDER")
        if provider is not None and value is None:
            raise ValueError("is required when TEXT_FALLBACK_PROVIDER is set")
        if provider is not None and (provider, value) not in PRICES:
            raise ValueError("is not priced for TEXT_FALLBACK_PROVIDER in app/providers/pricing.py")
        return value

    @field_validator("image_model")
    @classmethod
    def _priced_image_model(cls, value: str) -> str:
        if ("openai", value) not in IMAGE_PRICES:
            raise ValueError("is not in IMAGE_PRICES in app/providers/pricing.py")
        return value

    @field_validator("otel_exporter_otlp_endpoint")
    @classmethod
    def _valid_otlp_endpoint(cls, value: str | None) -> str | None:
        if not value:
            return None  # empty means off, like an unset one
        url = urlsplit(value)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.query
            or "@" in url.netloc
        ):
            raise ValueError("must be an http(s) URL without credentials or a query")
        return value

    @field_validator("weather_api_key")
    @classmethod
    def _empty_is_off(cls, value: SecretStr | None) -> SecretStr | None:
        return value if value and value.get_secret_value() else None

    @field_validator("sentry_dsn")
    @classmethod
    def _valid_dsn(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value():
            return None  # an empty SENTRY_DSN= means Sentry is off, like an unset one
        try:
            Dsn(value.get_secret_value())
        except BadDsn:
            # A fixed message: BadDsn repeats parts of the DSN.
            raise ValueError("is not a valid Sentry DSN") from None
        return value


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        lines = [f"  {str(err['loc'][0]).upper()}: {err['msg']}" for err in exc.errors()]
        # from None: the pydantic error repeats rejected values, and DATABASE_URL has a password.
        raise ConfigError("\n".join(["Invalid configuration:", *lines])) from None
