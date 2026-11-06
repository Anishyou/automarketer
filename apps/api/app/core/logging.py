import logging

import structlog


def configure_logging(level: str) -> None:
    """One JSON object per line on stdout; events below `level` are dropped."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(),
    )
    # uvicorn's access log prints raw paths and query strings (photo request tokens, signed URLs);
    # RequestContextMiddleware already logs every request, redacted.
    logging.getLogger("uvicorn.access").disabled = True
