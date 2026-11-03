import json
from collections.abc import Iterator
from typing import Any

import pytest
import sentry_sdk

from app.core.settings import Settings, get_settings
from tests.helpers import SENTRY_TEST_DSN, make_app, reset_sentry, sentry_mod


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("SENTRY_DSN", "METRICS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    reset_sentry()
    yield
    reset_sentry()
    get_settings.cache_clear()


def event_with_secrets() -> dict[str, Any]:
    return {
        "message": "failed for a@b.com",
        "logentry": {"message": "login a@b.com", "formatted": "login a@b.com"},
        "request": {
            "method": "POST",
            "url": "http://test/v1/auth/login?token=secret-token",
            "query_string": "token=secret-token",
            "headers": {
                "Cookie": "am_session=secret-token",
                "Authorization": "Bearer secret-token",
            },
            "cookies": {"am_session": "secret-token"},
            "data": {"password": "hunter2"},
            "env": {"REMOTE_ADDR": "10.0.0.1"},
        },
        "user": {"id": "u-1", "email": "a@b.com", "ip_address": "10.0.0.1", "username": "maya"},
        "exception": {
            "values": [
                {
                    "type": "IntegrityError",
                    "value": "Key (email)=(a@b.com) already exists; "
                    "connect postgresql+asyncpg://u:pw123@db/x failed",
                }
            ]
        },
        "extra": {"who": "a@b.com", "url": "https://bob:pw123@host/path"},
        "tags": {"request_id": "req-1", "job_id": "j-1", "job_type": "noop"},
    }


class TestNFR_O5:
    def test_nfr_o5_1_no_dsn_means_sentry_stays_off(self) -> None:
        settings = Settings(_env_file=None)
        assert getattr(settings, "sentry_dsn", None) is None
        sentry_mod().init_sentry(settings, "api")
        make_app()
        assert sentry_sdk.get_client().is_active() is False

    def test_nfr_o5_1_a_dsn_turns_sentry_on_when_the_app_is_built(self) -> None:
        make_app(sentry_dsn=SENTRY_TEST_DSN)
        assert sentry_sdk.get_client().is_active() is True

    def test_nfr_o5_2_invalid_dsn_fails_at_startup_without_leaking_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SENTRY_DSN", "not-a-dsn")
        with pytest.raises(Exception) as exc:  # noqa: PT011
            make_app_from_env()
        text = str(exc.value)
        assert "not-a-dsn" not in text
        if type(exc.value).__name__ == "ConfigError":
            assert "SENTRY_DSN" in text

    def test_nfr_o5_2_dsn_error_never_echoes_its_parts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # sentry_sdk's BadDsn would repeat the project part: "Invalid project in DSN ('...')".
        monkeypatch.setenv("SENTRY_DSN", "https://key@example.invalid/secret-project")
        with pytest.raises(Exception) as exc:  # noqa: PT011
            get_settings()
        assert "SENTRY_DSN" in str(exc.value)
        assert "secret-project" not in str(exc.value)

    def test_nfr_o5_2_empty_dsn_means_sentry_is_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SENTRY_DSN", "")
        assert get_settings().sentry_dsn is None

    def test_nfr_o5_3_scrub_event_strips_request_user_and_secrets(self) -> None:
        result = sentry_mod().scrub_event(event_with_secrets(), {})
        assert result is not None
        assert result["request"] == {"method": "POST"}
        assert result["user"] == {"id": "u-1"}
        dumped = json.dumps(result)
        for secret in ("secret-token", "hunter2", "a@b.com", "pw123"):
            assert secret not in dumped, secret
        value = result["exception"]["values"][0]["value"]
        assert "[email]" in value
        assert "postgresql+asyncpg://[redacted]@db/x" in value
        assert "https://[redacted]@host/path" in result["extra"]["url"]
        assert result["extra"]["who"] == "[email]"
        assert result["message"] == "failed for [email]"
        assert result["logentry"]["message"] == "login [email]"
        assert result["logentry"]["formatted"] == "login [email]"

    def test_nfr_o5_3_scrub_event_keeps_the_correlation_tags(self) -> None:
        result = sentry_mod().scrub_event(event_with_secrets(), {})
        assert result is not None
        assert result["tags"] == {"request_id": "req-1", "job_id": "j-1", "job_type": "noop"}

    @pytest.mark.parametrize(
        ("value", "leftovers"),
        [
            ("Key (email)=(ü@exämple.com) already exists", ("ü@", "exämple")),
            ("user jöhn@example.com failed", ("jöhn", "example.com")),
        ],
    )
    def test_nfr_o5_4_non_ascii_emails_are_fully_scrubbed(
        self, value: str, leftovers: tuple[str, ...]
    ) -> None:
        event = {"exception": {"values": [{"type": "Boom", "value": value}]}}
        result = sentry_mod().scrub_event(event, {})
        assert result is not None
        dumped = json.dumps(result, ensure_ascii=False)
        assert "[email]" in dumped
        for leftover in leftovers:
            assert leftover not in dumped, leftover

    def test_nfr_o5_4_malformed_event_is_dropped_instead_of_raising(self) -> None:
        assert sentry_mod().scrub_event({"exception": "not-a-dict"}, {}) is None


def make_app_from_env() -> Any:
    """What startup does: settings from the environment, then the app."""
    from app.main import create_app

    return create_app(get_settings())
