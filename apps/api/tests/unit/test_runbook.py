"""docs/RUNBOOK.md and CLAUDE.md (NFR-D2): what the operator guide and the agent reference must
say. The demo credentials are read from app.seed, so they appear here only as names."""

import importlib
import os
import re
from pathlib import Path
from typing import Any

import pytest

from app.core.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[4]
RUNBOOK = REPO_ROOT / "docs" / "RUNBOOK.md"
CLAUDE = REPO_ROOT / "CLAUDE.md"
SKIP_DIRS = {
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "htmlcov",
    "node_modules",
    ".git",
}


def runbook() -> str:
    return RUNBOOK.read_text(encoding="utf-8")


def files_under(root: Path) -> Any:
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            if not name.startswith(".coverage"):
                yield Path(folder) / name


class TestNFR_D2:
    def test_nfr_d2_21_runbook_names_every_setting_in_upper_case(self) -> None:
        text = runbook()
        missing = [name.upper() for name in Settings.model_fields if name.upper() not in text]
        assert missing == []

    @pytest.mark.parametrize(
        "needle",
        [
            "app.seed.DEMO_EMAIL",
            "app.seed.DEMO_PASSWORD",
            "make seed",
            "pg_dump",
            "quota_exceeded",
            "`CAP_RENDERS_PER_DAY` is defined but not enforced",
        ],
    )
    def test_nfr_d2_21_runbook_contains(self, needle: str) -> None:
        assert needle in runbook()

    def test_nfr_d2_21_a_paragraph_warns_that_the_demo_login_is_public(self) -> None:
        paragraphs = re.split(r"\n\s*\n", runbook())
        assert [p for p in paragraphs if "app.seed.DEMO_PASSWORD" in p and "public" in p]

    @pytest.mark.parametrize(
        "heading",
        [
            "Run locally",
            "Deploy",
            "Environment",
            "Limits and retention",
            "Backups and restore",
            "Incidents",
        ],
    )
    def test_nfr_d2_21_runbook_has_the_heading(self, heading: str) -> None:
        headings = re.findall(r"^#+\s+(.*?)\s*$", runbook(), flags=re.MULTILINE)
        assert heading in headings

    @pytest.mark.parametrize(
        "needle",
        [
            "CAP_POSTS_PER_DAY",
            "CAP_RENDERS_PER_DAY",
            "CAP_REQUESTS_PER_DAY",
            "docs/RUNBOOK.md",
            "make seed",
            "apps/api/app/services/quotas.py",
            "apps/api/app/services/retention.py",
            "apps/api/app/seed.py",
        ],
    )
    def test_nfr_d2_21_claude_md_contains(self, needle: str) -> None:
        assert needle in CLAUDE.read_text(encoding="utf-8")

    def test_nfr_d2_21_demo_credentials_appear_only_in_the_seed_module(self) -> None:
        seed = importlib.import_module("app.seed")
        literals = [seed.DEMO_EMAIL.encode(), seed.DEMO_PASSWORD.encode()]
        seed_file = REPO_ROOT / "apps" / "api" / "app" / "seed.py"
        assert seed_file.is_file()
        scanned = [
            *files_under(REPO_ROOT / "docs"),
            CLAUDE,
            *files_under(REPO_ROOT / "apps" / "api"),
        ]
        found = [
            f"{path.relative_to(REPO_ROOT)}: {literal.decode()}"
            for path in scanned
            if path != seed_file
            for data in [path.read_bytes()]
            for literal in literals
            if literal in data
        ]
        assert found == []
