import importlib
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.settings import Settings, get_settings

REPO_ROOT = Path(__file__).resolve().parents[4]
ENV_VARS = ("LOG_LEVEL", "PROVIDERS", "CORS_ORIGINS", "DATABASE_URL")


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
