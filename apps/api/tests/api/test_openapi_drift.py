import importlib
import json
from pathlib import Path

from app.core.settings import Settings

COMMITTED = Path(__file__).resolve().parents[3] / "web" / "lib" / "api" / "openapi.json"


def _generated() -> str:
    from app.main import create_app

    app = create_app(Settings(_env_file=None, storage_backend="local"))
    return json.dumps(app.openapi(), indent=2) + "\n"


class TestFR_M4:
    def test_fr_m4_export_module_exists(self) -> None:
        importlib.import_module("app.openapi_export")

    def test_fr_m4_committed_openapi_matches_app(self) -> None:
        assert COMMITTED.exists(), "apps/web/lib/api/openapi.json is missing; run `pnpm gen:api`"
        committed = COMMITTED.read_bytes().decode()
        assert committed == _generated(), (
            "apps/web/lib/api/openapi.json is out of date; run `pnpm gen:api` in apps/web"
        )

    def test_fr_m4_committed_openapi_has_auth_paths(self) -> None:
        paths = json.loads(COMMITTED.read_text(encoding="utf-8"))["paths"]
        for p in ("/v1/auth/login", "/v1/auth/signup", "/v1/auth/logout", "/v1/me"):
            assert p in paths
