"""Test-side controls for the V0 Playwright journey (NFR-T3): the e2e worker launcher and ctl.
Both refuse to run unless the providers are fake and the database is on this machine."""

import sys
from typing import NoReturn

from sqlalchemy.engine import make_url

from app.core.settings import ConfigError, Settings, get_settings

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def refuse(why: str) -> NoReturn:
    print(f"e2e: refused, {why}", file=sys.stderr)
    raise SystemExit(2)


def guard() -> Settings:
    """Exits 2 with one stderr line unless PROVIDERS=fake and DATABASE_URL is on a loopback host."""
    try:
        settings = get_settings()
    except ConfigError as exc:
        # ConfigError names the variables, never their values; joined to keep one stderr line.
        refuse("; ".join(line.strip() for line in str(exc).splitlines()))
    if settings.providers != "fake" or make_url(settings.database_url).host not in LOOPBACK:
        refuse("needs PROVIDERS=fake and a loopback DATABASE_URL")
    return settings
