import re
import uuid
from typing import Any

from fastapi import FastAPI

from app.main import app
from tests.helpers import API_ROOT, client_for, make_app

METHODS = {"get", "put", "post", "delete", "options", "head", "patch"}
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
PUBLIC = {
    ("GET", "/health"),
    ("GET", "/ready"),
    ("GET", "/metrics"),  # not session-authorized: protected by METRICS_TOKEN (bearer) instead
    ("GET", "/v1/storage/{key}"),
    ("POST", "/v1/auth/signup"),
    ("POST", "/v1/auth/login"),
    ("GET", "/v1/photo-requests/{token}"),
    ("POST", "/v1/photo-requests/{token}/pin"),
    ("POST", "/v1/photo-requests/{token}/files"),
    ("POST", "/v1/approval-links/{token}"),
    ("POST", "/v1/approval-links/{token}/undo"),
    ("GET", "/v1/invite-links/{token}"),
    ("POST", "/v1/invite-links/{token}/accept"),
    ("POST", "/v1/invite-links/{token}/decline"),
    ("GET", "/v1/client-reviews/{token}"),
    ("POST", "/v1/client-reviews/{token}/posts/{post_id}/approve"),
    ("POST", "/v1/client-reviews/{token}/posts/{post_id}/comments"),
    ("GET", "/l/{code}"),  # the short-link redirect (FR-I7)
}
SESSION_ONLY = {("POST", "/v1/auth/logout"), ("GET", "/v1/me")}

Operation = tuple[str, str]


def operations(application: FastAPI) -> dict[Operation, dict[str, Any]]:
    return {
        (method.upper(), path): op
        for path, item in application.openapi()["paths"].items()
        for method, op in item.items()
        if method in METHODS
    }


async def unprotected(application: FastAPI) -> list[Operation]:
    """Operations outside PUBLIC that lack OpenAPI security or answer a cookie-less call with
    anything but 401 unauthenticated."""
    bad: list[Operation] = []
    async with client_for(application) as c:
        for (method, path), op in operations(application).items():
            if (method, path) in PUBLIC:
                continue
            url = re.sub(r"\{[^}]+\}", lambda _: str(uuid.uuid4()), path)
            body: dict[str, Any] | None = {} if method in MUTATING else None
            response = await c.request(method, url, json=body)
            code = response.json().get("error", {}).get("code") if response.content else None
            if not op.get("security") or response.status_code != 401 or code != "unauthenticated":
                bad.append((method, path))
    return bad


class TestNFR_S1:
    async def test_nfr_s1_9_every_route_protected_or_allow_listed(self) -> None:
        assert await unprotected(app) == []

    def test_nfr_s1_9_workspace_routes_are_checked(self) -> None:
        ops = operations(app)
        assert ("GET", "/v1/workspaces/{workspace_id}") in ops
        assert ("PATCH", "/v1/workspaces/{workspace_id}") in ops

    def test_nfr_s1_9_allow_lists_have_no_stale_entries(self) -> None:
        assert set(operations(app)) >= PUBLIC | SESSION_ONLY

    async def test_nfr_s1_10_negative_control_reports_an_open_route(self) -> None:
        extra = make_app()

        @extra.get("/v1/t/open")
        async def open_route() -> dict[str, str]:
            return {"ok": "yes"}

        assert await unprotected(extra) == [("GET", "/v1/t/open")]

    def test_nfr_s1_11_no_include_in_schema_in_app(self) -> None:
        hits = [
            p.relative_to(API_ROOT).as_posix()
            for p in (API_ROOT / "app").rglob("*.py")
            if "include_in_schema" in p.read_text(encoding="utf-8")
        ]
        assert hits == []


class TestNFR_O3:
    def test_nfr_o3_13_metrics_is_in_openapi_without_a_token(self) -> None:
        assert ("GET", "/metrics") in operations(make_app())


class TestFR_I7:
    def test_fr_i7_15_redirect_is_public_and_click_reads_are_not(self) -> None:
        ops = operations(app)
        assert ("GET", "/l/{code}") in ops
        assert ("GET", "/l/{code}") in PUBLIC
        for read in (
            ("GET", "/v1/posts/{post_id}/clicks"),
            ("GET", "/v1/brands/{brand_id}/clicks"),
        ):
            assert read in ops
            assert read not in PUBLIC
            assert ops[read].get("security")
