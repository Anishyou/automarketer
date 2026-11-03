import importlib
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.settings import Settings, get_settings

REPO_ROOT = Path(__file__).resolve().parents[4]
ENV_VARS = (
    "LOG_LEVEL",
    "PROVIDERS",
    "CORS_ORIGINS",
    "DATABASE_URL",
    "STORAGE_BACKEND",
    "STORAGE_LOCAL_ROOT",
    "STORAGE_SIGNING_KEY",
    "PUBLIC_API_URL",
    "S3_BUCKET",
    "S3_ENDPOINT_URL",
    "S3_REGION",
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
