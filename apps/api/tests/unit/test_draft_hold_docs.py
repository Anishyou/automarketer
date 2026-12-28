"""What docs/DESIGN.md, docs/RUNBOOK.md and CLAUDE.md must say about holding a new brand's drafts
for its owner photos (FR-E1, FR-N1)."""

import pytest

from tests.unit.test_unpublish_docs import CLAUDE, DESIGN, RUNBOOK, bullet, joined, paragraphs

PROTOTYPE_PHOTOS = (
    '- **Photos (FR-N1):** "Ask for real photos", "Real photos beat AI images. We\'ll text or '
    'email the owner a link; they pick photos from their phone.", `PhotoRequestForm`. After '
    '"Send link", "Skip for now" is gone and Continue is the only way forward.'
)


class TestFrE1DraftHoldDocs:
    @pytest.mark.parametrize(
        "needle",
        [
            "photo request is answered (10 minutes after the last file), expires or is skipped",
            "at most 7 days from creation when no photo request is sent",
            "The tick writes nothing for a held brand",
            "Write posts still writes during the hold",
            "Owner photos re-pick the visuals of unapproved drafts",
            "go back through the check",
            'the calendar says until when under "Write posts automatically"',
        ],
    )
    def test_fr_e1_runbook_hold_paragraph_says(self, needle: str) -> None:
        text = RUNBOOK.read_text(encoding="utf-8")
        section = text[text.index("Automatic post writing (FR-E1)") : text.index("Retention (NFR-")]
        (found,) = [p for p in paragraphs(section) if "`Brand.drafts_held_until`" in p]
        assert needle in found

    def test_fr_e1_runbook_off_switch_bullet_says_the_wizard_brand_is_held(self) -> None:
        text = RUNBOOK.read_text(encoding="utf-8")
        assert "plans the first calendar without it" not in joined(text)
        assert (
            "brand created through the onboarding wizard is held until its photos arrive"
            in bullet(text, "under `PROVIDERS=real`, switch it off before")
        )

    def test_fr_e1_claude_posts_bullet_says_the_tick_skips_held_brands(self) -> None:
        posts = bullet(CLAUDE.read_text(encoding="utf-8"), "Posts (FR-E1/E2/N2)")
        assert "except for a brand whose `drafts_held_until` is in the future" in posts

    @pytest.mark.parametrize(
        "needle",
        [
            "`Brand.drafts_held_until`",
            "`LIFETIME` (7 days)",
            "unless a file already came",
            "`SETTLE` (10 minutes)",
            "`POST /v1/brands/{brand_id}/photo-requests/skip`",
            "`photo_repick`",
            "`_repick_candidates`",
            "`post_generation.OWNER_PHOTO_ARRIVED`",
            "It never touches",
        ],
    )
    def test_fr_e1_claude_photo_requests_bullet_says(self, needle: str) -> None:
        text = CLAUDE.read_text(encoding="utf-8")
        assert needle in bullet(text, "`apps/api/app/services/photo_requests.py`")

    @pytest.mark.parametrize(
        "sentence",
        [
            'On Photos, "Skip for now" tells the API and moves on when it answers; while it runs, '
            'it, "Back", "Exit" and "Send link" are disabled, and it is disabled while "Send link" '
            "runs.",
            'A failed skip toasts "Something went wrong" / "Check your connection and try again." '
            'and stays, with focus back on "Skip for now".',
            "While the server holds the brand's drafts for its photos and automatic writing is on, "
            "the First calendar lead adds \"We'll write the drafts once the photos arrive, or when "
            'the link expires."; so not after a skip, even when a link is sent afterwards.',
        ],
    )
    def test_fr_e1_design_real_onboarding_says(self, sentence: str) -> None:
        text = DESIGN.read_text(encoding="utf-8")
        assert sentence in bullet(text, "`/onboarding` (`app/(public)/onboarding/`")

    def test_fr_e1_design_prototype_photos_bullet_is_unchanged(self) -> None:
        assert bullet(DESIGN.read_text(encoding="utf-8"), "**Photos (FR-N1):**") == PROTOTYPE_PHOTOS
