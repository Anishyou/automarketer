"""Digest cadence (FR-G6): next_digest_at is pure; the preview script needs no database. The
build's modules are imported at call time."""

import importlib
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, time
from typing import Any

import pytest

from tests.helpers import API_ROOT


def next_at(
    after: datetime, cadence: str, tz_name: str, quiet: tuple[time, time] | None = None
) -> datetime:
    found: datetime = importlib.import_module("app.services.approval.digest").next_digest_at(
        after, cadence, tz_name, quiet
    )
    return found


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


LONDON = "Europe/London"
NEW_YORK = "America/New_York"


class TestFR_G6_Cadence:
    # Mon 16 Nov 2026; London is on GMT, so local times equal UTC there.
    @pytest.mark.parametrize(
        ("after", "cadence", "quiet", "want"),
        [
            (utc(2026, 11, 16, 7, 59), "daily", None, utc(2026, 11, 16, 8, 0)),
            (utc(2026, 11, 16, 8, 0), "daily", None, utc(2026, 11, 17, 8, 0)),
            (utc(2026, 11, 17, 12, 0), "weekly", None, utc(2026, 11, 23, 8, 0)),
            (utc(2026, 11, 16, 3, 0), "daily", (time(7, 0), time(9, 30)), utc(2026, 11, 16, 9, 30)),
            (utc(2026, 11, 16, 3, 0), "daily", (time(22, 0), time(9, 0)), utc(2026, 11, 16, 9, 0)),
            (utc(2026, 11, 16, 3, 0), "daily", (time(6, 0), time(7, 0)), utc(2026, 11, 16, 8, 0)),
            (utc(2026, 11, 16, 3, 0), "daily", (time(7, 0), time(2, 0)), utc(2026, 11, 17, 2, 0)),
            (utc(2026, 11, 16, 3, 0), "weekly", (time(7, 0), time(2, 0)), utc(2026, 11, 17, 2, 0)),
        ],
        ids=[
            "daily_before_8",
            "daily_at_8_is_tomorrow",
            "weekly_from_tuesday",
            "quiet_until_0930",
            "wrapping_quiet_until_0900",
            "quiet_before_8_changes_nothing",
            "daily_wrapping_from_0700_moves_to_0200_next_day",
            "weekly_wrapping_from_0700_moves_to_tuesday_0200",
        ],
    )
    def test_fr_g6_12_london_cases(
        self, after: datetime, cadence: str, quiet: tuple[time, time] | None, want: datetime
    ) -> None:
        assert next_at(after, cadence, LONDON, quiet) == want

    def test_fr_g6_12_auckland_is_already_the_next_day(self) -> None:
        # 20:30Z on the 10th is 09:30 on the 11th in Auckland (NZDT, +13): the 12th at 08:00.
        assert next_at(utc(2026, 11, 10, 20, 30), "daily", "Pacific/Auckland") == utc(
            2026, 11, 11, 19, 0
        )

    def test_fr_g6_12_the_day_after_the_london_clock_change_is_0800_gmt(self) -> None:
        # BST ended on Sun 25 Oct 2026 at 01:00Z.
        assert next_at(utc(2026, 10, 25, 9, 0), "daily", LONDON) == utc(2026, 10, 26, 8, 0)

    def test_fr_g6_12_quiet_end_in_the_spring_gap_is_shifted_forward(self) -> None:
        # Sat 13 Mar 2027 07:00 EST; 02:30 on Sun 14 Mar does not exist: 03:30 EDT.
        found = next_at(utc(2027, 3, 13, 12, 0), "daily", NEW_YORK, (time(7, 0), time(2, 30)))
        assert found == utc(2027, 3, 14, 7, 30)

    def test_fr_g6_12_ambiguous_quiet_end_takes_the_first_occurrence(self) -> None:
        # Sat 31 Oct 2026 07:00 EDT; 01:30 on Sun 1 Nov happens twice: the EDT one.
        found = next_at(utc(2026, 10, 31, 11, 0), "daily", NEW_YORK, (time(7, 0), time(1, 30)))
        assert found == utc(2026, 11, 1, 5, 30)

    def test_fr_g6_12_result_is_strictly_after(self) -> None:
        for cadence in ("daily", "weekly"):
            for quiet in (None, (time(7, 0), time(2, 0)), (time(22, 0), time(9, 0))):
                after = utc(2026, 11, 16, 8, 0)
                found = next_at(after, cadence, LONDON, quiet)
                assert found > after
                assert next_at(found, cadence, LONDON, quiet) > found


def run_preview(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in os.environ.items() if k not in {"PROVIDERS", "APPROVAL_LINK_KEY"}}
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "app.services.approval.preview", *args],
        cwd=API_ROOT,
        env={**base, **env},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


class TestFR_G6_Preview:
    def test_fr_g6_18_preview_prints_a_sample_digest_without_a_database(self) -> None:
        out = run_preview(PROVIDERS="fake", DATABASE_URL="postgresql+asyncpg://u:p@localhost:1/no")
        assert out.returncode == 0, out.stderr
        assert "posts are ready for your OK" in out.stdout
        html = out.stdout.lower()
        assert "<html" in html
        for banned in ("<script", "<link", 'rel="stylesheet"'):
            assert banned not in html

    def test_fr_g6_18_dev_links_refuse_to_run_unless_providers_is_fake(self) -> None:
        real: dict[str, Any] = {
            "PROVIDERS": "real",
            "OPENAI_API_KEY": "sk-test",
            "SMTP_HOST": "smtp.example.com",
            "EMAIL_FROM": "hi@example.com",
            "APPROVAL_LINK_KEY": "approval-link-key-" + "k" * 32,
        }
        out = run_preview("--links", str(uuid.uuid4()), "--user", "a@example.com", **real)
        assert out.returncode != 0
        # A refusal, not a crash.
        assert "Traceback" not in out.stderr
        assert "/a/" not in out.stdout
        assert "fake" in (out.stdout + out.stderr).lower()
