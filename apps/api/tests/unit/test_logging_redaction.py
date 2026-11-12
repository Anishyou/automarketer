"""Log redaction (NFR-S6): configure_logging replaces secret-named values before rendering."""

import importlib
import json
from collections.abc import Iterator
from typing import Any

import pytest
import structlog

REDACTED_KEYS = {
    "profile_key",
    "api_key",
    "private_key",
    "token",
    "authorization",
    "media_url",
    "connect_url",
    "password",
    "secret",
}
# The same names in other cases: the match is on the lowercase name.
MIXED = ("Profile_Key", "API_KEY", "Authorization", "Media_URL", "Token", "SECRET")


@pytest.fixture
def json_logging() -> Iterator[None]:
    importlib.import_module("app.core.logging").configure_logging("INFO")
    yield
    structlog.reset_defaults()


def lines(out: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for raw in out.splitlines():
        try:
            parsed = json.loads(raw)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            found.append(parsed)
    return found


class TestNFR_S6:
    # AC 18
    def test_nfr_s6_18_redacted_keys_are_the_listed_names(self) -> None:
        assert importlib.import_module("app.core.logging").REDACTED_KEYS == REDACTED_KEYS

    def test_nfr_s6_18_every_secret_name_prints_redacted(
        self, json_logging: None, capsys: pytest.CaptureFixture[str]
    ) -> None:
        names = sorted(REDACTED_KEYS) + list(MIXED)
        values = {name: f"value-{i}-q7z" for i, name in enumerate(names)}
        structlog.get_logger().info("redaction_check", platform="instagram", **values)
        out = capsys.readouterr().out
        [entry] = [e for e in lines(out) if e.get("event") == "redaction_check"]
        for name in names:
            assert entry[name] == "[redacted]", name
        for value in values.values():
            assert value not in out
        assert entry["platform"] == "instagram"
        assert entry["level"] == "info"

    def test_nfr_s6_18_bound_values_are_redacted_too(
        self, json_logging: None, capsys: pytest.CaptureFixture[str]
    ) -> None:
        log = structlog.get_logger().bind(profile_key="bound-secret-q7z")
        log.info("redaction_bound", connect_url="https://partner.example/connect?jwt=q7z")
        out = capsys.readouterr().out
        [entry] = [e for e in lines(out) if e.get("event") == "redaction_bound"]
        assert entry["profile_key"] == entry["connect_url"] == "[redacted]"
        assert "q7z" not in out
