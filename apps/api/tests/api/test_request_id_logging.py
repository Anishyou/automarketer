import importlib
import json
import logging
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


TOKEN = "pr-secret-token-1234567890"  # noqa: S105


class TestFR_N1_Logs:
    def test_fr_n1_uvicorn_access_log_never_prints_the_token(
        self, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        make_app()
        caplog.set_level(logging.INFO)
        # The call uvicorn's httptools/h11 protocols make for every response.
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', "1.2.3.4:5", "GET", f"/v1/photo-requests/{TOKEN}", "1.1", 200
        )
        out = capsys.readouterr()
        assert TOKEN not in caplog.text + out.out + out.err

    async def test_fr_n1_unhandled_error_logs_the_redacted_path(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        async def boom(*args: Any) -> None:
            raise RuntimeError("down")

        monkeypatch.setattr(importlib.import_module("app.services.photo_requests"), "read", boom)
        async with client_for(make_app(), raise_app_exceptions=False) as c:
            r = await c.get(f"/v1/photo-requests/{TOKEN}")
        assert r.status_code == 500
        out = capsys.readouterr()
        assert TOKEN not in out.out + out.err
        errors = [line for line in log_lines(out.out) if line.get("event") == "unhandled_error"]
        assert [line["path"] for line in errors] == ["/v1/photo-requests/{token}"]


LINK_TOKEN = "0190a1b2c3d47e5f8a9b0c1d2e3f4a5b.a.c2VjcmV0LWFwcHJvdmFsLXNpZ25hdHVyZQ"  # noqa: S105


class TestFR_G7_Logs:
    def test_fr_g7_11_uvicorn_access_log_never_prints_the_token(
        self, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        make_app()
        caplog.set_level(logging.INFO)
        for path in (f"/v1/approval-links/{LINK_TOKEN}", f"/v1/approval-links/{LINK_TOKEN}/undo"):
            logging.getLogger("uvicorn.access").info(
                '%s - "%s %s HTTP/%s" %d', "1.2.3.4:5", "POST", path, "1.1", 200
            )
        out = capsys.readouterr()
        assert LINK_TOKEN not in caplog.text + out.out + out.err
        assert "approval-links" not in out.out + out.err  # the record prints nothing at all

    async def test_fr_g7_11_request_and_error_logs_redact_the_token_and_keep_undo(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        async def boom(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("down")

        links = importlib.import_module("app.services.approval.links")
        router = importlib.import_module("app.api.approval_links")
        for name in ("tap", "undo"):
            monkeypatch.setattr(links, name, boom)
            monkeypatch.setattr(router, name, boom, raising=False)
        async with client_for(make_app(), raise_app_exceptions=False) as c:
            tapped = await c.post(f"/v1/approval-links/{LINK_TOKEN}", json={})
            undone = await c.post(f"/v1/approval-links/{LINK_TOKEN}/undo")
        assert (tapped.status_code, undone.status_code) == (500, 500)
        out = capsys.readouterr()
        assert LINK_TOKEN not in out.out + out.err
        lines = log_lines(out.out)
        want = ["/v1/approval-links/{token}", "/v1/approval-links/{token}/undo"]
        errors = [line["path"] for line in lines if line.get("event") == "unhandled_error"]
        finished = [line["path"] for line in lines if line.get("event") == "request_finished"]
        assert errors == want
        assert finished == want


class TestFR_G5_Logs:
    async def test_fr_g5_request_logs_redact_the_client_link_token(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = f"/v1/client-reviews/{LINK_TOKEN}/posts/{TOKEN}/comments"
        async with client_for(make_app()) as c:
            await c.post(path, json={})
        out = capsys.readouterr()
        assert LINK_TOKEN not in out.out + out.err
        (done,) = [x for x in log_lines(out.out) if x.get("event") == "request_finished"]
        assert done["path"] == f"/v1/client-reviews/{{token}}/posts/{TOKEN}/comments"
