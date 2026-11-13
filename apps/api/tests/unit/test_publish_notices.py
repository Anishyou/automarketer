"""Publish-failed and export-ready emails (FR-H4): `render` and `release_at` are pure. The build's
modules are imported at call time."""

import html
import importlib
from datetime import UTC, datetime, time
from typing import Any

import pytest

BRAND = "Nori Ramen"
WHEN = "Tue 16 Jun, 08:30"
URL = "https://app.example/posts/0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b"
TO = "owner@example.com"
FAILED_SUBJECT = "A post couldn't be published"
EXPORTED_SUBJECT = "A post is ready to post by hand"


def render(kind: str, *, reason: str | None = "Suspended.", brand: str = BRAND) -> Any:
    return importlib.import_module("app.services.approval.notice_email").render(
        kind, brand=brand, when=WHEN, url=URL, to=TO, failure_reason=reason
    )


def release_at(at: datetime, tz: str, quiet: tuple[time, time] | None) -> datetime:
    found: datetime = importlib.import_module("app.services.approval.notices").release_at(
        at, tz, quiet
    )
    return found


def utc(
    year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0
) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


def lines(body: str) -> list[str]:
    return [line for line in body.split("\n") if line]


class TestFR_H4_PublishNotices:
    # AC 10: render
    def test_fr_h4_10_a_script_in_the_reason_is_escaped_in_html_and_verbatim_in_text(self) -> None:
        reason = "<script>alert(1)</script>"
        email = render("failed", reason=reason)
        assert f"Why: {reason}" in email.text
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in email.html
        assert "<script>" not in email.html

    @pytest.mark.parametrize("reason", [None, ""])
    def test_fr_h4_10_no_reason_leaves_the_why_line_out(self, reason: str | None) -> None:
        email = render("failed", reason=reason)
        assert "Why:" not in email.text
        assert "Why:" not in email.html
        assert "Open the post to see what happened: " + URL in email.text

    def test_fr_h4_10_a_long_reason_with_newlines_becomes_one_line_of_500_characters(self) -> None:
        reason = "\n\n  ".join(["x" * 19] * 30)
        assert len(reason) > 600
        capped = " ".join(["x" * 19] * 30)[:499] + "…"
        assert len(capped) == 500
        email = render("failed", reason=reason)
        why = [line for line in email.text.split("\n") if line.startswith("Why:")]
        assert why == [f"Why: {capped}"]
        assert capped in email.html

    def test_fr_h4_10_a_reason_of_exactly_500_characters_is_kept_whole(self) -> None:
        reason = "y" * 500
        assert f"Why: {reason}\n" in render("failed", reason=reason).text

    def test_fr_h4_10_the_reason_is_stripped(self) -> None:
        assert "Why: Suspended.\n" in render("failed", reason="  \n Suspended.\t\n").text

    @pytest.mark.parametrize(
        ("kind", "subject"), [("failed", FAILED_SUBJECT), ("exported", EXPORTED_SUBJECT)]
    )
    def test_fr_h4_10_subjects_hold_no_brand_or_reason(self, kind: str, subject: str) -> None:
        email = render(kind, reason="Suspended-zx7q")
        assert email.subject == subject
        assert BRAND not in email.subject
        assert "Suspended-zx7q" not in email.subject
        assert email.to == TO

    def test_fr_h4_10_failed_text_is_exact(self) -> None:
        email = render("failed", brand="Your brand", reason="Suspended.")
        assert email.text == (
            "AutoMarketer\n\nHi,\n\nA post couldn't be published\n\n"
            f"Your brand's post for {WHEN} hit a problem.\n\n"
            "Why: Suspended.\n\n"
            f"Open the post to see what happened: {URL}\n\n"
            "--\nYou get this email because you approve posts for Your brand.\n"
            f"Sent by AutoMarketer to {TO}\n"
        )

    def test_fr_h4_10_exported_text_lines_in_order(self) -> None:
        email = render("exported", reason=None)
        assert lines(email.text) == [
            "AutoMarketer",
            "Hi,",
            EXPORTED_SUBJECT,
            f"{BRAND}'s post for {WHEN} has an export ready: "
            "its media and caption, to post by hand.",
            f"Download it from the post: {URL}",
            "--",
            f"You get this email because you approve posts for {BRAND}.",
            f"Sent by AutoMarketer to {TO}",
        ]

    def test_fr_h4_10_failed_never_says_try_again(self) -> None:
        email = render("failed", reason="Check Instagram before you publish this post again.")
        for body in (email.text, html.unescape(email.html)):
            assert "try again" not in body.lower()
            assert "didn't go out" not in body

    @pytest.mark.parametrize(
        ("kind", "subject", "line", "preheader"),
        [
            (
                "failed",
                FAILED_SUBJECT,
                "Open the post to see what happened.",
                f"{BRAND}'s post for {WHEN} hit a problem.",
            ),
            (
                "exported",
                EXPORTED_SUBJECT,
                "Download it from the post.",
                f"{BRAND}'s post for {WHEN} has an export ready: its media and caption, "
                "to post by hand.",
            ),
        ],
    )
    def test_fr_h4_10_html_has_the_button_the_line_and_the_footer(
        self, kind: str, subject: str, line: str, preheader: str
    ) -> None:
        email = render(kind)
        body = html.unescape(email.html)
        assert f'href="{URL}"' in email.html
        assert "Open the post" in body
        assert line in body
        assert preheader in body
        assert "<h1" in body
        assert subject in body
        assert f"You get this email because you approve posts for {BRAND}." in body
        assert f"Sent by AutoMarketer to {TO}" in body

    def test_fr_h4_10_the_brand_is_escaped_in_html(self) -> None:
        email = render("failed", brand="<b>Nori</b>")
        assert "<b>Nori</b>" not in email.html
        assert "<b>Nori</b>" in email.text


class TestFR_H4_ReleaseAt:
    LONDON = "Europe/London"  # GMT in November: local time is UTC
    DAY = (time(9, 0), time(17, 0))
    NIGHT = (time(22, 0), time(7, 0))

    @pytest.mark.parametrize(
        ("at", "tz", "quiet", "want"),
        [
            (utc(2026, 11, 16, 12), LONDON, None, utc(2026, 11, 16, 12)),
            (utc(2026, 11, 16, 8, 59, 59), LONDON, DAY, utc(2026, 11, 16, 8, 59, 59)),
            (utc(2026, 11, 16, 17, 0, 1), LONDON, DAY, utc(2026, 11, 16, 17, 0, 1)),
            (utc(2026, 11, 16, 12), LONDON, NIGHT, utc(2026, 11, 16, 12)),
            (utc(2026, 11, 16, 9, 0), LONDON, DAY, utc(2026, 11, 16, 17, 0)),
            (utc(2026, 11, 16, 17, 0), LONDON, DAY, utc(2026, 11, 16, 17, 0)),
            (utc(2026, 11, 16, 22, 0), LONDON, NIGHT, utc(2026, 11, 17, 7, 0)),
            (utc(2026, 11, 16, 7, 0), LONDON, NIGHT, utc(2026, 11, 16, 7, 0)),
            (utc(2026, 11, 16, 16, 59, 30), LONDON, DAY, utc(2026, 11, 16, 17, 0)),
            (utc(2026, 11, 16, 6, 59, 59), LONDON, NIGHT, utc(2026, 11, 16, 7, 0)),
            (utc(2026, 11, 16, 23, 59, 59), LONDON, NIGHT, utc(2026, 11, 17, 7, 0)),
            (utc(2026, 11, 16, 0, 0), LONDON, NIGHT, utc(2026, 11, 16, 7, 0)),
        ],
        ids=[
            "no_quiet_hours",
            "just_before_the_window",
            "just_after_the_window",
            "outside_a_wrapping_window",
            "at_start_is_held_to_end",
            "at_end_is_free",
            "wrapping_at_start_is_held_to_next_day_end",
            "wrapping_at_end_is_free",
            "seconds_just_before_end_are_held",
            "wrapping_seconds_just_before_end_are_held",
            "wrapping_just_before_midnight",
            "wrapping_at_midnight",
        ],
    )
    def test_fr_h4_11_boundaries(
        self, at: datetime, tz: str, quiet: tuple[time, time] | None, want: datetime
    ) -> None:
        got = release_at(at, tz, quiet)
        assert got == want
        assert got >= at

    @pytest.mark.parametrize(
        ("at", "tz", "quiet", "want"),
        [
            # Auckland is UTC+12 in June. 10:00 local on the 16th is the 15th in UTC.
            (utc(2026, 6, 15, 22, 0), "Pacific/Auckland", DAY, utc(2026, 6, 16, 5, 0)),
            # 03:00 local on the 16th (the 15th in UTC) is held to 07:00 the same local day.
            (utc(2026, 6, 15, 15, 0), "Pacific/Auckland", NIGHT, utc(2026, 6, 15, 19, 0)),
            # 23:00 local on the 16th is held to 07:00 on the 17th.
            (utc(2026, 6, 16, 11, 0), "Pacific/Auckland", NIGHT, utc(2026, 6, 16, 19, 0)),
            # Los Angeles is UTC-8 in November: 23:00 local on the 16th is the 17th in UTC.
            (utc(2026, 11, 17, 7, 0), "America/Los_Angeles", NIGHT, utc(2026, 11, 17, 15, 0)),
        ],
        ids=[
            "auckland_daytime_window",
            "auckland_after_midnight_part",
            "auckland_before_midnight_part",
            "los_angeles_local_date_behind_utc",
        ],
    )
    def test_fr_h4_11_the_local_day_is_never_the_utc_day(
        self, at: datetime, tz: str, quiet: tuple[time, time], want: datetime
    ) -> None:
        got = release_at(at, tz, quiet)
        assert got == want
        assert got >= at

    def test_fr_h4_11_an_end_in_the_spring_forward_gap(self) -> None:
        # 2026-03-29 01:30 does not exist in London; 23:00 GMT on the 28th is held to it.
        at = utc(2026, 3, 28, 23, 0)
        got = release_at(at, "Europe/London", (time(22, 0), time(1, 30)))
        assert got == utc(2026, 3, 29, 1, 30)
        assert got >= at

    def test_fr_h4_11_an_ambiguous_end_after_fall_back_uses_the_second_occurrence(self) -> None:
        # The clocks go back at 02:00 BST on 2026-10-25, so 01:10 happens twice; this is the
        # second one (01:10 GMT = 01:10 UTC). 01:30 BST is 00:30 UTC, already past.
        at = utc(2026, 10, 25, 1, 10)
        got = release_at(at, "Europe/London", (time(22, 0), time(1, 30)))
        assert got == utc(2026, 10, 25, 1, 30)
        assert got > at

    def test_fr_h4_11_a_held_instant_is_strictly_later(self) -> None:
        at = utc(2026, 11, 16, 12, 0)
        assert release_at(at, self.LONDON, self.DAY) > at
