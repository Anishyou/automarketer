"""The data map and the API changelog keep up with the code."""

import re
from pathlib import Path

import app.domain  # noqa: F401  (registers every table)
from app.db.base import Base
from app.main import API_VERSION
from app.main import app as api

DOCS = Path(__file__).resolve().parents[4] / "docs"


def test_nfr_c4_the_data_map_has_a_row_for_every_table() -> None:
    rows = [r for r in (DOCS / "DATA_MAP.md").read_text().splitlines() if r.startswith("| `")]
    named = [name for r in rows for name in re.findall(r"`(\w+)`", r.split("|")[1])]
    assert sorted(named) == sorted(Base.metadata.tables)


def test_nfr_d4_the_changelog_starts_with_the_published_version() -> None:
    versions = re.findall(r"^## (\S+)$", (DOCS / "API_CHANGELOG.md").read_text(), re.MULTILINE)
    assert versions[0] == API_VERSION == api.openapi()["info"]["version"]
    assert versions == sorted(versions, key=lambda v: [int(n) for n in v.split(".")], reverse=True)
