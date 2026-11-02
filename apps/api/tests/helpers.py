"""Test helpers. Names from the not-yet-written app are looked up dynamically."""

import importlib
from typing import Any

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.settings import Settings


def make_app(**overrides: Any) -> FastAPI:
    """create_app(Settings(_env_file=None, **overrides)), called inside the test."""
    app: FastAPI = importlib.import_module("app.main").create_app(
        Settings(_env_file=None, **overrides)
    )
    return app


def app_error(*args: Any, **kwargs: Any) -> Exception:
    err: Exception = importlib.import_module("app.core.errors").AppError(*args, **kwargs)
    return err


def client_for(app: FastAPI, *, raise_app_exceptions: bool = True) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions),
        base_url="http://test",
    )
