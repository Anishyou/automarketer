import json
from typing import Any

import pytest

from tests.helpers import client_for, make_app


def log_lines(out: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for raw in out.splitlines():
        try:
            parsed = json.loads(raw)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            lines.append(parsed)
    return lines


class TestNFR_O1:
    async def test_nfr_o1_9_request_id_header(self) -> None:
        async with client_for(make_app()) as c:
            first = await c.get("/health")
            second = await c.get("/health")
            echoed = await c.get("/health", headers={"X-Request-ID": "abc-123"})
            too_long = await c.get("/health", headers={"X-Request-ID": "a" * 200})
            spaced = await c.get("/health", headers={"X-Request-ID": "has space"})
        assert first.headers["X-Request-ID"]
        assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]
        assert echoed.headers["X-Request-ID"] == "abc-123"
        assert too_long.headers["X-Request-ID"]
        assert too_long.headers["X-Request-ID"] != "a" * 200
        assert spaced.headers["X-Request-ID"]
        assert spaced.headers["X-Request-ID"] != "has space"

    async def test_nfr_o1_10_request_finished_json_line(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        app = make_app()
        async with client_for(app) as c:
            await c.get("/health", headers={"X-Request-ID": "req-1"})
        lines = [
            line
            for line in log_lines(capsys.readouterr().out)
            if line.get("event") == "request_finished"
        ]
        assert len(lines) == 1
        line = lines[0]
        assert line["request_id"] == "req-1"
        assert line["method"] == "GET"
        assert line["path"] == "/health"
        assert line["status_code"] == 200
        assert isinstance(line["duration_ms"], int | float)
        assert "level" in line
        assert "timestamp" in line

    async def test_nfr_o1_11_warning_level_drops_request_finished(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        app = make_app(log_level="WARNING")
        async with client_for(app) as c:
            await c.get("/health")
        events = [line.get("event") for line in log_lines(capsys.readouterr().out)]
        assert "request_finished" not in events

    async def test_nfr_o1_12_query_string_not_logged(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        app = make_app()
        async with client_for(app) as c:
            await c.get("/health?token=secret")
        captured = capsys.readouterr()
        assert "secret" not in captured.out
        assert "secret" not in captured.err
