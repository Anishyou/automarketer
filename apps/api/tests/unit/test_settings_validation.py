import base64
import importlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.core.settings import Settings, get_settings
from tests.helpers import REAL_ENV, real_settings

REPO_ROOT = Path(__file__).resolve().parents[4]
ENV_VARS = (
    "LOG_LEVEL",
    "PROVIDERS",
    "CORS_ORIGINS",
    "DATABASE_URL",
    "STORAGE_BACKEND",
    "STORAGE_LOCAL_ROOT",
    "STORAGE_SIGNING_KEY",
    "METRICS_TOKEN",
    "SENTRY_DSN",
    "PUBLIC_API_URL",
    "S3_BUCKET",
    "S3_ENDPOINT_URL",
    "S3_REGION",
    "OPENAI_API_KEY",
    "TEXT_PROVIDER",
    "TEXT_MODEL",
    "TEXT_FALLBACK_PROVIDER",
    "TEXT_FALLBACK_MODEL",
    "IMAGE_MODEL",
    "ANTHROPIC_API_KEY",
    "STABILITY_API_KEY",
    "IMAGE_PROVIDER",
    "IMAGE_FALLBACK_PROVIDER",
    "IMAGE_FALLBACK_MODEL",
    "PUBLIC_WEB_URL",
    "EMAIL_FROM",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "APPROVAL_LINK_KEY",
    "APP_LINK_DOMAIN",
    "TOKEN_ENCRYPTION_KEY",
    "AGGREGATOR_API_URL",
    "AGGREGATOR_API_KEY",
    "AGGREGATOR_DOMAIN",
    "AGGREGATOR_PRIVATE_KEY",
    "CAP_POSTS_PER_DAY",
    "CAP_BUDGET_USD_PER_MONTH",
    "CAP_RENDERS_PER_DAY",
    "CAP_REQUESTS_PER_DAY",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def config_error() -> type[Exception]:
    err: type[Exception] = importlib.import_module("app.core.settings").ConfigError
    return err


class TestFR_L1:
    def test_fr_l1_1_defaults(self) -> None:
        s = Settings(_env_file=None)
        assert s.log_level == "INFO"
        assert s.providers == "fake"
        assert s.model_dump()["cors_origins"] == ["http://localhost:5111"]

    def test_fr_l1_2_cors_origins_json_list(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CORS_ORIGINS", '["https://app.example.com","http://localhost:5111"]')
        assert Settings(_env_file=None).model_dump()["cors_origins"] == [
            "https://app.example.com",
            "http://localhost:5111",
        ]

    @pytest.mark.parametrize(
        "value",
        [
            '["*"]',
            '["https://app.example.com/"]',
            '["https://app.example.com/path"]',
            '["ftp://x.com"]',
            '["app.example.com"]',
        ],
    )
    def test_fr_l1_3_rejects_bad_cors_origin(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        monkeypatch.setenv("CORS_ORIGINS", value)
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert "CORS_ORIGINS" in str(exc.value)

    def test_fr_l1_4_bad_values_named_without_leaking_secret(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("LOG_LEVEL", "LOUD")
        monkeypatch.setenv("DATABASE_URL", "mysql://u:hunter2@db/x")
        with pytest.raises(config_error()) as exc:
            get_settings()
        message = str(exc.value)
        assert message.startswith("Invalid configuration")
        assert "LOG_LEVEL" in message
        assert "DATABASE_URL" in message
        assert "hunter2" not in message

    def test_fr_l1_19_entry_points_still_import(self) -> None:
        from app.core.settings import get_settings as gs
        from app.main import app

        assert app is not None
        assert gs is get_settings

    def test_fr_l1_20_claude_md_lists_core_modules(self) -> None:
        text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        for path in (
            "apps/api/app/core/settings.py",
            "apps/api/app/core/errors.py",
            "apps/api/app/core/logging.py",
        ):
            assert path in text

    def test_fr_l1_env_example_documents_cors_origins(self) -> None:
        text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
        assert "CORS_ORIGINS=" in text


SECRET = "sk-secret-value"  # noqa: S105


class TestFR_L1_Providers:
    @pytest.mark.parametrize(
        ("env", "named"),
        [
            ({"PROVIDERS": "real"}, "OPENAI_API_KEY"),
            ({"TEXT_MODEL": "gpt-nope"}, "TEXT_MODEL"),
            ({"TEXT_MODEL": "gpt-4o-mini"}, "TEXT_MODEL"),  # retired
            ({"IMAGE_MODEL": "gpt-image-1"}, "IMAGE_MODEL"),  # retired
            ({"IMAGE_MODEL": "gpt-6-luna"}, "IMAGE_MODEL"),  # a text model
            ({"TEXT_PROVIDER": "gemini"}, "TEXT_PROVIDER"),
            ({"TEXT_PROVIDER": "anthropic"}, "TEXT_MODEL"),  # the default model is OpenAI's
            ({"IMAGE_PROVIDER": "stability"}, "IMAGE_MODEL"),
            ({"IMAGE_FALLBACK_PROVIDER": "stability"}, "IMAGE_FALLBACK_MODEL"),
            ({"IMAGE_FALLBACK_MODEL": "stable-image-core"}, "IMAGE_FALLBACK_MODEL"),
            ({"ANTHROPIC_API_KEY": "sk-secret-value\n"}, "ANTHROPIC_API_KEY"),
            ({"STABILITY_API_KEY": "sk-secret value"}, "STABILITY_API_KEY"),
            ({"TEXT_FALLBACK_PROVIDER": "openai"}, "TEXT_FALLBACK_MODEL"),
            ({"TEXT_FALLBACK_MODEL": "gpt-6.1-terra"}, "TEXT_FALLBACK_MODEL"),
        ],
    )
    def test_fr_l1_16_bad_provider_env_is_named_without_leaking_the_secret(
        self, monkeypatch: pytest.MonkeyPatch, env: dict[str, str], named: str
    ) -> None:
        if env.get("PROVIDERS") != "real":
            monkeypatch.setenv("OPENAI_API_KEY", SECRET)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("EMAIL_FROM", "hello@example.com")
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        with pytest.raises(config_error()) as exc:
            get_settings()
        message = str(exc.value)
        assert any(line.strip().startswith(f"{named}:") for line in message.splitlines())
        assert SECRET not in message

    @pytest.mark.parametrize("model", ["gpt-nope", "gpt-4.1-mini"])
    def test_fr_l1_16_unpriced_fallback_model_is_named(
        self, monkeypatch: pytest.MonkeyPatch, model: str
    ) -> None:
        monkeypatch.setenv("TEXT_FALLBACK_PROVIDER", "openai")
        monkeypatch.setenv("TEXT_FALLBACK_MODEL", model)
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert "TEXT_FALLBACK_MODEL" in str(exc.value)

    def test_fr_l1_16_real_with_a_key_and_defaults_loads(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name, value in REAL_ENV.items():
            monkeypatch.setenv(name, value)
        monkeypatch.setenv("OPENAI_API_KEY", SECRET)
        s: Any = get_settings()
        assert s.providers == "real"
        assert s.openai_api_key is not None
        assert s.openai_api_key.get_secret_value() == SECRET
        assert s.text_provider == "openai"
        assert s.text_model == "gpt-6-luna"
        assert s.image_model == "gpt-image-2.6-flare"
        assert s.text_fallback_provider is None
        assert s.text_fallback_model is None
        assert SECRET not in repr(s)

    @pytest.mark.parametrize(
        ("name", "provider", "key"),
        [
            ("TEXT_PROVIDER", "anthropic", "ANTHROPIC_API_KEY"),
            ("TEXT_FALLBACK_PROVIDER", "anthropic", "ANTHROPIC_API_KEY"),
            ("IMAGE_PROVIDER", "stability", "STABILITY_API_KEY"),
            ("IMAGE_FALLBACK_PROVIDER", "stability", "STABILITY_API_KEY"),
        ],
    )
    def test_nfr_r7_a_provider_without_its_key_stops_the_start(
        self, monkeypatch: pytest.MonkeyPatch, name: str, provider: str, key: str
    ) -> None:
        for env, value in REAL_ENV.items():
            monkeypatch.setenv(env, value)
        monkeypatch.setenv(name, provider)
        monkeypatch.setenv("OPENAI_API_KEY", SECRET)
        model = "claude-sonnet-5-6" if provider == "anthropic" else "stable-image-core"
        monkeypatch.setenv(name.replace("PROVIDER", "MODEL"), model)
        monkeypatch.setenv(key, "")
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert f"{name}: Value error, needs {key}" in str(exc.value)
        get_settings.cache_clear()
        monkeypatch.setenv(key, SECRET)
        assert getattr(get_settings(), name.lower()) == provider

    def test_fr_l1_16_fake_default_needs_no_new_variables(self) -> None:
        s: Any = get_settings()
        assert s.providers == "fake"
        assert s.openai_api_key is None

    def test_fr_l1_16_env_vars_list_includes_the_new_variables(self) -> None:
        for name in (
            "PROVIDERS",
            "OPENAI_API_KEY",
            "TEXT_PROVIDER",
            "TEXT_MODEL",
            "TEXT_FALLBACK_PROVIDER",
            "TEXT_FALLBACK_MODEL",
            "ANTHROPIC_API_KEY",
            "STABILITY_API_KEY",
            "IMAGE_PROVIDER",
            "IMAGE_FALLBACK_PROVIDER",
            "IMAGE_FALLBACK_MODEL",
        ):
            assert name in ENV_VARS


class TestFR_L2:
    def test_fr_l2_17_claude_md_documents_the_provider_registry(self) -> None:
        text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        for needle in (
            "ProviderRegistry.structured()",
            "OPENAI_API_KEY",
            "TEXT_MODEL",
            "TEXT_FALLBACK_PROVIDER",
            "apps/api/app/providers/pricing.py",
            "apps/api/app/providers/text/",
        ):
            assert needle in text, needle


class TestNFR_P4:
    def test_nfr_p4_15_s3_backend_without_bucket_is_a_config_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("STORAGE_BACKEND", "s3")
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert "S3_BUCKET" in str(exc.value)

    def test_nfr_p4_15_s3_backend_with_bucket_builds_s3_storage(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("STORAGE_BACKEND", "s3")
        monkeypatch.setenv("S3_BUCKET", "b")
        storage = importlib.import_module("app.providers.storage").build_storage(get_settings())
        assert isinstance(storage, importlib.import_module("app.providers.storage.s3").S3Storage)

    def test_nfr_p4_15_public_api_url_with_a_path_is_rejected_and_named(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PUBLIC_API_URL", "http://x/path")
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert "PUBLIC_API_URL" in str(exc.value)

    def test_nfr_p4_15_unknown_storage_backend_is_rejected_and_named(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("STORAGE_BACKEND", "gcs")
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert "STORAGE_BACKEND" in str(exc.value)

    def test_nfr_p4_15_short_signing_key_is_rejected_and_named(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("STORAGE_SIGNING_KEY", "short")
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert "STORAGE_SIGNING_KEY" in str(exc.value)
        assert "short" not in str(exc.value)


class TestNFR_O3:
    def test_nfr_o3_16_short_metrics_token_is_rejected_and_named(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("METRICS_TOKEN", "short")
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert "METRICS_TOKEN" in str(exc.value)
        assert "short" not in str(exc.value)

    def test_nfr_o3_16_a_32_character_token_loads(self, monkeypatch: pytest.MonkeyPatch) -> None:
        token = "k" * 32
        monkeypatch.setenv("METRICS_TOKEN", token)
        s: Any = get_settings()
        assert s.metrics_token.get_secret_value() == token
        assert token not in repr(s)

    def test_nfr_o3_16_token_and_dsn_are_optional(self) -> None:
        s: Any = get_settings()
        assert s.metrics_token is None
        assert s.sentry_dsn is None


class TestFR_N1:
    def test_fr_n1_real_needs_smtp_host_and_email_from(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PROVIDERS", "real")
        monkeypatch.setenv("OPENAI_API_KEY", SECRET)
        with pytest.raises(config_error()) as exc:
            get_settings()
        message = str(exc.value)
        assert message.startswith("Invalid configuration")
        assert "SMTP_HOST" in message
        assert "EMAIL_FROM" in message

    def test_fr_n1_defaults_and_secret_password(self, monkeypatch: pytest.MonkeyPatch) -> None:
        s: Any = get_settings()
        assert s.public_web_url == "http://localhost:5111"
        assert s.smtp_port == 587
        monkeypatch.setenv("SMTP_PASSWORD", "hunter2-smtp")
        assert "hunter2-smtp" not in repr(get_settings())

    def test_fr_n1_public_web_url_with_a_path_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PUBLIC_WEB_URL", "https://app.example.com/path")
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert "PUBLIC_WEB_URL" in str(exc.value)


class TestFR_G7_Settings:
    def real_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Every real-mode variable but APPROVAL_LINK_KEY (lesson 19: from REAL_ENV)."""
        for name, value in REAL_ENV.items():
            if name != "APPROVAL_LINK_KEY":
                monkeypatch.setenv(name, value)

    @pytest.mark.parametrize("key", [None, "k" * 31], ids=["unset", "31_characters"])
    def test_fr_g7_19_real_needs_an_approval_link_key_of_32_characters(
        self, monkeypatch: pytest.MonkeyPatch, key: str | None
    ) -> None:
        self.real_env(monkeypatch)
        if key is not None:
            monkeypatch.setenv("APPROVAL_LINK_KEY", key)
        with pytest.raises(config_error()) as exc:
            get_settings()
        lines = [line.strip() for line in str(exc.value).splitlines()]
        assert any(line.startswith("APPROVAL_LINK_KEY:") for line in lines), lines
        assert "k" * 31 not in str(exc.value)

    def test_fr_g7_19_real_with_a_32_character_key_loads(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.real_env(monkeypatch)
        monkeypatch.setenv("APPROVAL_LINK_KEY", "k" * 32)
        s: Any = get_settings()
        assert s.approval_link_key.get_secret_value() == "k" * 32
        assert "k" * 32 not in repr(s)

    def test_fr_g7_19_fake_without_the_key_loads(self) -> None:
        s: Any = get_settings()
        assert s.providers == "fake"
        assert s.approval_link_key is None

    def test_fr_g7_19_real_settings_helper_builds_valid_real_settings(self) -> None:
        s: Any = real_settings()
        assert s.providers == "real"
        assert len(s.approval_link_key.get_secret_value()) >= 32
        assert "APPROVAL_LINK_KEY" in ENV_VARS


class TestFR_I7:
    @pytest.mark.parametrize("value", ["https://go.example.com/", "go.example.com"])
    def test_fr_i7_14_bad_app_link_domain_is_named(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        monkeypatch.setenv("APP_LINK_DOMAIN", value)
        with pytest.raises(config_error()) as exc:
            get_settings()
        message = str(exc.value)
        assert message.startswith("Invalid configuration")
        assert "APP_LINK_DOMAIN" in message

    def test_fr_i7_14_an_exact_origin_loads(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APP_LINK_DOMAIN", "https://go.example.com")
        assert get_settings().model_dump()["app_link_domain"] == "https://go.example.com"

    def test_fr_i7_14_unset_links_use_public_api_url(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PUBLIC_API_URL", "http://api.example.com:9000")
        assert Settings(_env_file=None).model_dump()["app_link_domain"] is None
        assert get_settings().model_dump()["app_link_domain"] is None
        links = importlib.import_module("app.services.links")
        text = "Go http://a.co"
        want = len(text) - len("http://a.co") + len("http://api.example.com:9000") + 14
        assert links.published_length("facebook", text, []) == want

    def test_fr_i7_17_claude_md_documents_short_links(self) -> None:
        text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        assert "APP_LINK_DOMAIN" in text
        assert "Short links (FR-I7)" in text
        assert "/l/<code>" in text


NEW_REAL = (
    "TOKEN_ENCRYPTION_KEY",
    "AGGREGATOR_API_URL",
    "AGGREGATOR_API_KEY",
    "AGGREGATOR_DOMAIN",
    "AGGREGATOR_PRIVATE_KEY",
)
B64_ERROR = "TOKEN_ENCRYPTION_KEY: Value error, must be 32 bytes, base64-encoded"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def set_real(monkeypatch: pytest.MonkeyPatch, *without: str) -> None:
    for name, value in REAL_ENV.items():
        if name not in without:
            monkeypatch.setenv(name, value)


def error_lines(exc: pytest.ExceptionInfo[Exception]) -> list[str]:
    return [line.strip() for line in str(exc.value).splitlines()]


# 32 bytes whose standard base64 has "+" and "/", so the URL-safe form has "-" and "_".
URLSAFE_BYTES = bytes([0xFB, 0xFF, 0xBF] * 10 + [0xFB, 0xFF])


class TestNFR_S6:
    # AC 16: the new variables
    def test_nfr_s6_16_env_vars_list_includes_the_new_variables(self) -> None:
        for name in NEW_REAL:
            assert name in ENV_VARS
        assert set(NEW_REAL) <= set(REAL_ENV)

    @pytest.mark.parametrize("missing", NEW_REAL)
    def test_nfr_s6_16_real_needs_each_variable(
        self, monkeypatch: pytest.MonkeyPatch, missing: str
    ) -> None:
        set_real(monkeypatch, missing)
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert f"{missing}: Value error, is required when PROVIDERS is real" in error_lines(exc)
        for name, value in REAL_ENV.items():
            if name != "PROVIDERS" and len(value) > 8:
                assert value not in str(exc.value)

    def test_nfr_s6_16_real_with_every_variable_loads(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        set_real(monkeypatch)
        s: Any = get_settings()
        assert s.providers == "real"
        assert s.aggregator_api_url == REAL_ENV["AGGREGATOR_API_URL"]
        assert s.aggregator_domain == REAL_ENV["AGGREGATOR_DOMAIN"]
        assert s.aggregator_api_key.get_secret_value() == REAL_ENV["AGGREGATOR_API_KEY"]
        assert s.aggregator_private_key.get_secret_value() == REAL_ENV["AGGREGATOR_PRIVATE_KEY"]
        assert s.token_encryption_key.get_secret_value() == REAL_ENV["TOKEN_ENCRYPTION_KEY"]
        for name in ("AGGREGATOR_API_KEY", "AGGREGATOR_PRIVATE_KEY", "TOKEN_ENCRYPTION_KEY"):
            assert REAL_ENV[name] not in repr(s)

    @pytest.mark.parametrize(
        "value",
        [
            b64(b"k" * 31),
            b64(b"k" * 33),
            base64.urlsafe_b64encode(URLSAFE_BYTES).decode(),
            b64(b"k" * 32)[:20] + chr(10) + b64(b"k" * 32)[20:],
            b64(b"k" * 32) + chr(10),
            b64(b"k" * 32).rstrip("="),
            "not base64 at all!",
        ],
        ids=[
            "31_bytes",
            "33_bytes",
            "urlsafe",
            "embedded_newline",
            "trailing_newline",
            "unpadded",
            "garbage",
        ],
    )
    @pytest.mark.parametrize("providers", ["fake", "real"])
    def test_nfr_s6_16_token_encryption_key_must_be_32_base64_bytes(
        self, monkeypatch: pytest.MonkeyPatch, value: str, providers: str
    ) -> None:
        assert "-" in base64.urlsafe_b64encode(URLSAFE_BYTES).decode()
        if providers == "real":
            set_real(monkeypatch)
        monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", value)
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert B64_ERROR in error_lines(exc)
        assert value.strip() not in str(exc.value)

    def test_nfr_s6_16_a_valid_key_loads_in_fake_mode(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        value = b64(URLSAFE_BYTES)
        monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", value)
        s: Any = get_settings()
        assert s.token_encryption_key.get_secret_value() == value

    @pytest.mark.parametrize(
        "url",
        [
            "http://aggregator.example",
            "https://aggregator.example/api",
            "https://aggregator.example/",
            "aggregator.example",
        ],
    )
    @pytest.mark.parametrize("providers", ["fake", "real"])
    def test_nfr_s6_16_aggregator_api_url_must_be_an_https_origin(
        self, monkeypatch: pytest.MonkeyPatch, url: str, providers: str
    ) -> None:
        if providers == "real":
            set_real(monkeypatch)
        monkeypatch.setenv("AGGREGATOR_API_URL", url)
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert any(line.startswith("AGGREGATOR_API_URL:") for line in error_lines(exc))

    def test_nfr_s6_16_an_https_origin_with_a_port_loads(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AGGREGATOR_API_URL", "https://aggregator.example:8443")
        assert get_settings().aggregator_api_url == "https://aggregator.example:8443"

    def test_nfr_s6_16_real_local_storage_needs_a_signing_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        set_real(monkeypatch, "STORAGE_SIGNING_KEY")
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert (
            "STORAGE_SIGNING_KEY: Value error, is required when PROVIDERS is real and "
            "STORAGE_BACKEND is local"
        ) in error_lines(exc)

    @pytest.mark.parametrize(
        "url",
        [
            "http://localhost:5110",
            "https://localhost",
            "https://localhost:5110",
            "https://127.0.0.1:5110",
            "http://api.example.com",
        ],
    )
    def test_nfr_s6_16_real_local_storage_needs_a_public_https_api_url(
        self, monkeypatch: pytest.MonkeyPatch, url: str
    ) -> None:
        set_real(monkeypatch)
        monkeypatch.setenv("PUBLIC_API_URL", url)
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert (
            "PUBLIC_API_URL: Value error, must be a public https origin when PROVIDERS is real "
            "and STORAGE_BACKEND is local"
        ) in error_lines(exc)

    def test_nfr_s6_16_real_s3_storage_needs_neither(self, monkeypatch: pytest.MonkeyPatch) -> None:
        set_real(monkeypatch, "STORAGE_SIGNING_KEY", "PUBLIC_API_URL")
        monkeypatch.setenv("STORAGE_BACKEND", "s3")
        monkeypatch.setenv("S3_BUCKET", "b")
        assert get_settings().providers == "real"

    def test_nfr_s6_16_fake_mode_starts_without_the_new_variables(self) -> None:
        s: Any = get_settings()
        assert s.providers == "fake"
        assert s.token_encryption_key is None
        assert s.aggregator_api_url is None
        assert s.aggregator_api_key is None
        assert s.aggregator_domain is None
        assert s.aggregator_private_key is None

    @pytest.mark.parametrize(
        "value",
        ["test-api-key" + chr(10), "test api key", "test-api-k" + chr(0xE9) + "y"],
        ids=["trailing_newline", "space", "non_ascii"],
    )
    @pytest.mark.parametrize("providers", ["fake", "real"])
    def test_nfr_s6_16_aggregator_api_key_must_be_header_safe(
        self, monkeypatch: pytest.MonkeyPatch, value: str, providers: str
    ) -> None:
        """A key that can't go into the Authorization header fails at startup, not on every
        publish (where h11 refuses it unsent and the post would be left in doubt)."""
        if providers == "real":
            set_real(monkeypatch)
        monkeypatch.setenv("AGGREGATOR_API_KEY", value)
        with pytest.raises(config_error()) as exc:
            get_settings()
        assert (
            "AGGREGATOR_API_KEY: Value error, must be printable ASCII with no spaces or line breaks"
        ) in error_lines(exc)
        assert value.strip() not in str(exc.value)


CAPS = {
    "CAP_POSTS_PER_DAY": ("cap_posts_per_day", "CAP_POSTS_DEFAULT", 50),
    "CAP_RENDERS_PER_DAY": ("cap_renders_per_day", "CAP_RENDERS_DEFAULT", 20),
    "CAP_REQUESTS_PER_DAY": ("cap_requests_per_day", "CAP_REQUESTS_DEFAULT", 1000),
}


class TestFR_L3:
    def test_fr_l3_1_defaults(self) -> None:
        s: Any = get_settings()
        mod = importlib.import_module("app.core.settings")
        assert mod.CAP_MAX == 100000
        for _, (attr, constant, default) in CAPS.items():
            assert getattr(s, attr) == default
            assert getattr(mod, constant) == default

    @pytest.mark.parametrize("name", list(CAPS))
    @pytest.mark.parametrize("value", ["0", "100001", "ten", "-1", "1.5"])
    def test_fr_l3_1_rejects_bad_values_and_names_the_variable(
        self, monkeypatch: pytest.MonkeyPatch, name: str, value: str
    ) -> None:
        monkeypatch.setenv(name, value)
        with pytest.raises(config_error()) as exc:
            get_settings()
        lines = str(exc.value).splitlines()
        assert lines[0] == "Invalid configuration:"
        assert [line for line in lines[1:] if line.strip().startswith(name)], str(exc.value)

    def test_fr_l3_the_monthly_budget_cap_is_50_by_default(self) -> None:
        s: Any = get_settings()
        assert s.cap_budget_usd_per_month == 50

    @pytest.mark.parametrize("value", ["0", "0.99", "100001", "5.001", "lots"])
    def test_fr_l3_the_monthly_budget_cap_is_checked(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        monkeypatch.setenv("CAP_BUDGET_USD_PER_MONTH", value)
        with pytest.raises(config_error(), match="CAP_BUDGET_USD_PER_MONTH"):
            get_settings()

    @pytest.mark.parametrize("name", list(CAPS))
    @pytest.mark.parametrize("value", [1, 100000])
    def test_fr_l3_1_accepts_the_bounds(
        self, monkeypatch: pytest.MonkeyPatch, name: str, value: int
    ) -> None:
        monkeypatch.setenv(name, str(value))
        s: Any = get_settings()
        assert getattr(s, CAPS[name][0]) == value
