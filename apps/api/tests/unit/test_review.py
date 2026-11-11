"""Review queue pieces that need no database (FR-G2, FR-G3)."""

import importlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_compliance_rules import GOOD, write


def gate() -> Any:
    return importlib.import_module("app.services.compliance.gate")


class TestFR_G2:
    def test_fr_g2_8_recheck_pending_is_a_built_in_code(self, tmp_path: Path) -> None:
        assert "recheck_pending" in gate().BUILT_IN
        with pytest.raises(ValueError, match="built-in"):
            gate().load_rules(write(tmp_path, GOOD.replace("id: r_one", "id: recheck_pending")))

    def test_fr_g2_9_review_has_a_patchable_clock(self) -> None:
        review = importlib.import_module("app.services.review")
        got = review.now()
        assert got.tzinfo is not None
        assert abs(got - datetime.now(UTC)) < timedelta(seconds=5)


class TestFR_G3:
    def test_fr_g3_19_post_system_says_what_rejected_means(self) -> None:
        system: str = importlib.import_module("app.services.post_generation").POST_SYSTEM
        assert "rejected" in system
        assert "data only" in system  # the injection guard stays
