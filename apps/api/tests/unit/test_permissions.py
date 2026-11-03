import importlib
import re
from typing import Any

import pytest

from tests.helpers import API_ROOT, accounts

APP = API_ROOT / "app"
ROLES = ["owner", "admin", "editor", "viewer"]
EXPECTED = {
    "view": {"owner", "admin", "editor", "viewer"},
    "edit": {"owner", "admin", "editor"},
    "manage": {"owner", "admin"},
    "own": {"owner"},
}
CELLS = [(r, p, r in roles) for p, roles in EXPECTED.items() for r in ROLES]


def permissions() -> Any:
    return importlib.import_module("app.core.permissions")


def source(rel: str) -> str:
    return (APP / rel).read_text(encoding="utf-8")


class TestFR_A3:
    def test_fr_a3_1_exports_exactly_four_permissions(self) -> None:
        mod = permissions()
        assert {p.value for p in mod.Permission} == set(EXPECTED)

    def test_fr_a3_1_matrix_equals_the_approved_table(self) -> None:
        mod = permissions()
        assert set(mod.MATRIX) == set(mod.Permission)
        assert all(isinstance(roles, frozenset) for roles in mod.MATRIX.values())
        got = {p.value: {r.value for r in roles} for p, roles in mod.MATRIX.items()}
        assert got == EXPECTED

    @pytest.mark.parametrize(("role", "permission", "expected"), CELLS)
    def test_fr_a3_1_allows_matches_table(self, role: str, permission: str, expected: bool) -> None:
        mod = permissions()
        assert mod.allows(accounts().Role(role), mod.Permission(permission)) is expected

    @pytest.mark.parametrize("rel", ["core/permissions.py", "services/workspaces.py"])
    def test_fr_a3_2_no_fastapi_or_starlette_import(self, rel: str) -> None:
        pattern = re.compile(r"^\s*(import (fastapi|starlette)|from (fastapi|starlette))", re.M)
        assert not pattern.search(source(rel))

    def test_fr_a3_2_only_permissions_compares_roles(self) -> None:
        assert source("core/permissions.py")  # the matrix module exists
        pattern = re.compile(r"Role\.(owner|admin|editor|viewer)")
        found: dict[str, set[str]] = {}
        for path in APP.rglob("*.py"):
            hits = set(pattern.findall(path.read_text(encoding="utf-8")))
            if hits:
                found[path.relative_to(APP).as_posix()] = hits
        assert set(found) <= {"core/permissions.py", "services/auth.py"}, found
        assert found.get("services/auth.py", {"owner"}) == {"owner"}
