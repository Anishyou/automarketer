import re
import time
import uuid

import sentry_sdk
import structlog
from opentelemetry.trace import Span, SpanKind
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import tracing

log = structlog.get_logger()

# Inbound ids outside this set are replaced, never echoed (log injection).
REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,128}")
# A photo request token in the path is a credential (FR-N1): logged as {token}.
PHOTO_TOKEN_RE = re.compile(r"^/v1/photo-requests/[^/]+")
# So is an approval link token (FR-G7); a following /undo stays.
APPROVAL_TOKEN_RE = re.compile(r"^/v1/approval-links/[^/]+")
# And a client review link token (FR-G5); what follows stays.
CLIENT_TOKEN_RE = re.compile(r"^/v1/client-reviews/[^/]+")
# And an invite link token (FR-A5); a following /accept or /decline stays.
INVITE_TOKEN_RE = re.compile(r"^/v1/invite-links/[^/]+")


def redact_path(path: str) -> str:
    """The path as every log line writes it: credentials in it replaced."""
    path = PHOTO_TOKEN_RE.sub("/v1/photo-requests/{token}", path)
    path = APPROVAL_TOKEN_RE.sub("/v1/approval-links/{token}", path)
    path = CLIENT_TOKEN_RE.sub("/v1/client-reviews/{token}", path)
    return INVITE_TOKEN_RE.sub("/v1/invite-links/{token}", path)


SECURITY_HEADERS = {
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # The API answers JSON and media, never a page, so nothing in an answer may load or run
    # anything. media-src: a browser that opens a signed MP4 plays it in a page of its own.
    "Content-Security-Policy": "default-src 'none'; media-src 'self'; frame-ancestors 'none'",
}
# FastAPI's docs pages load their scripts and styles from a CDN and start with an inline script.
DOCS_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc"}
DOCS_CSP = "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"


class RequestContextMiddleware:
    """Request id, security headers and one `request_finished` log line per HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        inbound = Headers(scope=scope).get("x-request-id", "")
        request_id = inbound if REQUEST_ID_RE.fullmatch(inbound) else str(uuid.uuid4())
        # request.state reads scope["state"], so the error handlers see the id too.
        scope.setdefault("state", {})["request_id"] = request_id
        # On the per-request scope Sentry's ASGI integration opens, so an event joins the logs.
        sentry_sdk.set_tag("request_id", request_id)
        status_code = 500  # unless a response starts, an exception escaped to the 500 handler

        current: Span

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Trace-Id"] = tracing.trace_id(current)
                headers.update(SECURITY_HEADERS)
                if scope["path"] in DOCS_PATHS:
                    headers["Content-Security-Policy"] = DOCS_CSP
            await send(message)

        start = time.perf_counter()
        # A new trace each time: a caller's own traceparent is not trusted to choose the id.
        with (
            tracing.span(
                tracing.method(scope["method"]),
                SpanKind.SERVER,
                root=True,
                http__request__method=tracing.method(scope["method"]),
                request_id=request_id,
            ) as current,
            structlog.contextvars.bound_contextvars(
                request_id=request_id, trace_id=tracing.trace_id(current)
            ),
        ):
            try:
                await self.app(scope, receive, send_with_headers)
            finally:
                # The route's template, never the path: it can hold a token.
                route = getattr(scope.get("route"), "path", None)
                if route is not None:
                    current.update_name(f"{tracing.method(scope['method'])} {route}")
                    current.set_attribute("http.route", route)
                current.set_attribute("http.response.status_code", status_code)
                if status_code >= 500:
                    tracing.fail(current, str(status_code))
                log.info(
                    "request_finished",
                    method=scope["method"],
                    path=redact_path(scope["path"]),
                    status_code=status_code,
                    duration_ms=round((time.perf_counter() - start) * 1000, 2),
                )
