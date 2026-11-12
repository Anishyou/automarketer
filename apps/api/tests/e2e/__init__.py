"""Test-side controls for the V0 Playwright journey (NFR-T3): the e2e worker launcher and ctl.
Both refuse to run unless the providers are fake and the database is on this machine."""

import sys

from sqlalchemy.engine import make_url

from app.core.settings import ConfigError, Settings, get_settings

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def guard() -> Settings:
    """Exits 2 with one stderr line unless PROVIDERS=fake and DATABASE_URL is on a loopback host."""
    try:
        settings = get_settings()
    except ConfigError:
        settings = None
    if (
        settings is None
        or settings.providers != "fake"
        or make_url(settings.database_url).host not in LOOPBACK
    ):
        print("e2e: refused, needs PROVIDERS=fake and a loopback DATABASE_URL", file=sys.stderr)
        raise SystemExit(2)
    return settings
