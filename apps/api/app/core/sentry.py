"""Sentry error reporting (NFR-O5): off without SENTRY_DSN, and no PII leaves the process."""

import re
from typing import Any, Literal, cast

import sentry_sdk
from sentry_sdk.scrubber import DEFAULT_DENYLIST, EventScrubber
from sentry_sdk.transport import Transport
from sentry_sdk.types import Event, Hint

from app.core.settings import Settings

# \w is Unicode-aware, so non-ASCII addresses (jöhn@exämple.com) are caught whole.
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CREDENTIALS_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/\s@]+@")


def init_sentry(
    settings: Settings,
    component: Literal["api", "worker"],
    *,
    transport: Transport | None = None,
) -> None:
    if settings.sentry_dsn is None:
        return
    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        before_send=scrub_event,
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size="never",
        max_breadcrumbs=0,
        traces_sample_rate=0,  # tracing is NFR-O2
        event_scrubber=EventScrubber(
            recursive=True,
            denylist=DEFAULT_DENYLIST + ["am_session", "email", "database_url", "dsn"],
        ),
        transport=transport,
    )
    # The global scope: the api's per-request scopes and the worker's both inherit it.
    sentry_sdk.get_global_scope().set_tag("component", component)


def scrub_event(event: Event, hint: Hint) -> Event | None:
    """Request reduced to its method, user to its id, emails and URL credentials masked."""
    try:
        data = cast(dict[str, Any], event)  # a TypedDict, edited as a plain dict
        if "request" in data:
            data["request"] = {k: v for k, v in data["request"].items() if k == "method"}
        if "user" in data:
            data["user"] = {k: v for k, v in data["user"].items() if k == "id"}
        for key in ("message", "logentry", "extra"):
            if key in data:
                data[key] = _scrub(data[key])
        for value in data.get("exception", {}).get("values", []):
            if "value" in value:
                value["value"] = _scrub(value["value"])
        return event
    except Exception:
        return None  # an event that can't be scrubbed is dropped, never sent as is


def _scrub(obj: Any) -> Any:
    if isinstance(obj, str):
        return EMAIL_RE.sub("[email]", CREDENTIALS_RE.sub(r"\1[redacted]@", obj))
    if isinstance(obj, dict):
        return {k: _scrub(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    return obj
