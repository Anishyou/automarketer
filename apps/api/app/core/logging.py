import logging
from collections.abc import MutableMapping
from typing import Any

import structlog

# Event keys whose values never reach the output (NFR-S6), matched on the lowercase name.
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


def redact(_: Any, __: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    for key in event:
        if key.lower() in REDACTED_KEYS:
            event[key] = "[redacted]"
    return event


def configure_logging(level: str) -> None:
    """One JSON object per line on stdout; events below `level` are dropped."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            redact,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(),
    )
    # uvicorn's access log prints raw paths and query strings (photo request tokens, signed URLs);
    # RequestContextMiddleware already logs every request, redacted.
    logging.getLogger("uvicorn.access").disabled = True
