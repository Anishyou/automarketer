"""What docs/DESIGN.md, docs/RUNBOOK.md and CLAUDE.md must say about unpublish and the publish
token bucket (FR-H6, FR-H4). Each statement is checked in its own paragraph or bullet, with line
wraps joined."""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
DESIGN = REPO_ROOT / "docs" / "DESIGN.md"
RUNBOOK = REPO_ROOT / "docs" / "RUNBOOK.md"
CLAUDE = REPO_ROOT / "CLAUDE.md"

DESIGN_STRINGS = [
    "Remove from {platform}",
    "Remove this post from {platform}?",
    "We delete it on {platform}. You can't undo this.",
    "Removed from {platform} on {EEE d MMM, HH:mm}.",
    "{platform} doesn't let us remove posts.",
    "Ask an owner, admin or editor to remove posts.",
    "You can't remove posts",
    "This post is being published",
    "Couldn't remove it",
    "Reconnect",
    "No numbers were collected before it was removed.",
    "It goes out soon. The time on this page is the latest.",
]


def joined(text: str) -> str:
    return re.sub(r"\s*\n\s*", " ", text).strip()


def paragraphs(text: str) -> list[str]:
    return [joined(p) for p in re.split(r"\n\s*\n", text) if p.strip()]


def section(text: str, heading: str) -> str:
    """The body of the `## heading` section of a Markdown file."""
    body = text.split(f"\n## {heading}\n", 1)[1]
    return body.split("\n## ", 1)[0]


def bullet(text: str, start: str) -> str:
    """The top-level bullet whose first line starts with `- {start}`, wraps joined."""
    found = re.findall(
        r"^- " + re.escape(start) + r".*?(?=^- |^## |\Z)", text, flags=re.MULTILINE | re.DOTALL
    )
    assert len(found) == 1, start
    return joined(found[0])


class TestFR_H6_Docs:
    # AC 28
    def design_paragraph(self) -> str:
        text = DESIGN.read_text(encoding="utf-8")
        found = [p for p in paragraphs(text) if p.startswith("Real app (`/posts/[id]`):")]
        assert len(found) == 1
        return found[0]

    @pytest.mark.parametrize("needle", DESIGN_STRINGS)
    def test_fr_h6_28_design_post_detail_says(self, needle: str) -> None:
        assert needle in self.design_paragraph()

    def test_fr_h6_28_design_names_the_removed_badge_as_neutral(self) -> None:
        assert re.search(
            r"Removed[^.]{0,20}neutral|neutral[^.]{0,20}Removed", self.design_paragraph()
        )

    @pytest.mark.parametrize(
        "gone", ["We can't remove posts for you yet.", "It goes out within a minute."]
    )
    def test_fr_h6_28_design_drops_the_old_copy(self, gone: str) -> None:
        assert gone not in self.design_paragraph()
        assert gone not in joined(DESIGN.read_text(encoding="utf-8"))

    def test_fr_h6_28_runbook_limits_has_the_bucket_paragraph(self) -> None:
        body = section(RUNBOOK.read_text(encoding="utf-8"), "Limits and retention")
        found = [
            p
            for p in paragraphs(body)
            if "5 at once, then one every 72 minutes" in p and "per brand and platform" in p
        ]
        assert len(found) == 1

    def test_fr_h6_28_runbook_deploy_has_the_go_live_paragraph(self) -> None:
        body = section(RUNBOOK.read_text(encoding="utf-8"), "Deploy")
        found = [
            p for p in paragraphs(body) if p.startswith("Before go-live with `PROVIDERS=real`")
        ]
        assert len(found) == 1
        for needle in ("`DELETE /api/post`", "Instagram", "5 at once, then one every 72 minutes"):
            assert needle in found[0]

    def claude(self) -> str:
        return CLAUDE.read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        "needle",
        [
            "`take_bucket`",
            "`PUBLISH_BUCKET_CAPACITY`",
            "`PUBLISH_BUCKET_INTERVAL`",
            "`deferred`",
            "`Publisher.delete`",
            "`UNPUBLISHABLE`",
            "`app/services/unpublish.py`",
            "/v1/posts/{post_id}/unpublish",
            "`unpublished_at`",
        ],
    )
    def test_fr_h6_28_claude_publishing_bullet_says(self, needle: str) -> None:
        assert needle in bullet(self.claude(), "Publishing (FR-H2..H4")

    @pytest.mark.parametrize("needle", ["`DELETE /api/post`", "`deleted`"])
    def test_fr_h6_28_claude_aggregator_bullet_says(self, needle: str) -> None:
        assert needle in bullet(self.claude(), "Aggregator (FR-H8")

    def test_fr_h6_28_claude_safe_http_bullet_says_delete_never_follows(self) -> None:
        text = bullet(self.claude(), "`apps/api/app/core/safe_http.py`")
        assert (
            "`post()`, `delete()` and `get(follow_redirects=False)` never follow a redirect" in text
        )

    def test_fr_h6_28_claude_post_page_bullet_says_remove(self) -> None:
        text = bullet(self.claude(), "`apps/web/app/(app)/posts/[id]/`")
        assert "`unpublish`" in text
        assert "Remove" in text

    def test_fr_h6_28_claude_analytics_bullet_says_the_pull_skips(self) -> None:
        text = bullet(self.claude(), "Analytics (FR-I1/I2/I3)")
        assert "`unpublished_at`" in text
        assert "`next_pull_at`" in text
        assert "A future unpublish must make the pull skip" not in joined(self.claude())

    @pytest.mark.parametrize(
        "needle", ["`publishing.route_for`", "`links.as_sent`", "`check_variant`"]
    )
    def test_fr_h6_28_claude_posts_bullet_keeps(self, needle: str) -> None:
        assert needle in bullet(self.claude(), "Posts (FR-E1/E2/N2)")
