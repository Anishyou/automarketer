import importlib
import inspect
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from openai.lib._pydantic import to_strict_json_schema
from pydantic import BaseModel, ValidationError

REPO_ROOT = Path(__file__).resolve().parents[4]
LIMITS = {"instagram": 2200, "facebook": 63206, "gbp": 1500, "linkedin": 3000}
TAGS = {"instagram": (3, 5), "facebook": (5, 15), "gbp": (0, 0), "linkedin": (5, 15)}


def pg() -> Any:
    return importlib.import_module("app.services.post_generation")


def model(platform: str) -> type[BaseModel]:
    m: type[BaseModel] = pg().post_copy_model(platform)
    return m


def cap(platform: str) -> int:
    """The body cap; a pattern quantifier, since strict mode takes no maxLength."""
    n: int = pg().body_cap(pg().PLATFORM_RULES[platform])
    return n


def worst(platform: str) -> dict[str, Any]:
    """Every field at its maximum length and item count."""
    n = TAGS[platform][1]
    out: dict[str, Any] = {
        "hook": "h" * 150,
        "body": "b" * cap(platform),
        "cta": "c" * 150,
        "hashtags": [f"{i:02d}" + "x" * 28 for i in range(n)],
        "alt_text": "a" * 250,
        "image_subject": "s" * 300,
        "shows_real": True,
        "hook_on_image": True,
    }
    if platform == "instagram":
        out["first_comment"] = "f" * 500
    return out


def valid(platform: str) -> dict[str, Any]:
    out = worst(platform)
    out["body"] = "A short body.\nWith a second line.\tand a tab"
    out["hashtags"] = [f"tag{i}" for i in range(TAGS[platform][0])]
    return out


class TestFR_H8:
    def test_fr_h8_the_longest_linkedin_post_has_room_for_its_link(self) -> None:
        copy: Any = model("linkedin")(**worst("linkedin"))
        text = f"{copy.hook}\n\n{copy.body}\n\n{copy.cta}"
        caption = pg().compose("linkedin", text, copy.hashtags)
        assert LIMITS["linkedin"] - len(caption) >= 100


class TestFR_E1:
    @pytest.mark.parametrize("platform", list(LIMITS))
    def test_fr_e1_5_worst_case_caption_fits_every_platform(self, platform: str) -> None:
        copy: Any = model(platform)(**worst(platform))
        text = f"{copy.hook}\n\n{copy.body}\n\n{copy.cta}"
        caption = pg().compose(platform, text, list(copy.hashtags))
        assert len(caption) <= LIMITS[platform]

    def test_fr_e1_5_worst_case_caption_fits_instagram(self) -> None:
        self.test_fr_e1_5_worst_case_caption_fits_every_platform("instagram")

    def test_fr_e1_5_compose_shape(self) -> None:
        assert pg().compose("instagram", "T", ["a", "b"]) == "T\n\n#a #b"
        assert pg().compose("gbp", "T", []) == "T"

    @pytest.mark.parametrize("platform", list(LIMITS))
    def test_fr_e1_5_valid_copy_is_accepted(self, platform: str) -> None:
        model(platform)(**valid(platform))

    @pytest.mark.parametrize("platform", list(LIMITS))
    def test_fr_e1_5_body_one_over_the_cap_is_rejected(self, platform: str) -> None:
        with pytest.raises(ValidationError):
            model(platform)(**{**valid(platform), "body": "b" * (cap(platform) + 1)})

    @pytest.mark.parametrize("platform", list(LIMITS))
    def test_fr_e1_5_hook_with_a_newline_is_rejected(self, platform: str) -> None:
        with pytest.raises(ValidationError):
            model(platform)(**{**valid(platform), "hook": "one\ntwo"})

    @pytest.mark.parametrize("platform", list(LIMITS))
    @pytest.mark.parametrize("field", ["hook", "body", "cta", "alt_text", "image_subject"])
    def test_fr_e1_5_nul_is_rejected_in_every_text_field(self, platform: str, field: str) -> None:
        with pytest.raises(ValidationError):
            model(platform)(**{**valid(platform), field: "bad\x00text"})

    def test_fr_e1_5_nul_is_rejected_in_first_comment_and_hashtags(self) -> None:
        with pytest.raises(ValidationError):
            model("instagram")(**{**valid("instagram"), "first_comment": "x\x00"})
        tags = ["a\x00b", *valid("instagram")["hashtags"][1:]]
        with pytest.raises(ValidationError):
            model("instagram")(**{**valid("instagram"), "hashtags": tags})

    @pytest.mark.parametrize("platform", ["instagram", "facebook", "linkedin"])
    def test_fr_e1_5_hashtags_that_repeat_when_casefolded_are_rejected(self, platform: str) -> None:
        tags = ["Tag", "tag", "c", "d", "e"]
        with pytest.raises(ValidationError):
            model(platform)(**{**valid(platform), "hashtags": tags})

    @pytest.mark.parametrize("platform", list(LIMITS))
    def test_fr_e1_5_schema_is_strict_safe(self, platform: str) -> None:
        schema = json.dumps(to_strict_json_schema(model(platform)))
        assert "maxLength" not in schema
        assert "minLength" not in schema

    def test_fr_e1_5_first_comment_only_on_instagram(self) -> None:
        assert "first_comment" in model("instagram").model_json_schema()["properties"]
        for platform in ("facebook", "gbp", "linkedin"):
            assert "first_comment" not in model(platform).model_json_schema()["properties"]

    @pytest.mark.parametrize("platform", list(LIMITS))
    def test_fr_e1_5_hashtag_item_count_follows_the_platform(self, platform: str) -> None:
        lo, hi = TAGS[platform]
        props = model(platform).model_json_schema()["properties"]["hashtags"]
        assert props.get("minItems", 0) == lo
        assert props["maxItems"] == hi

    def test_fr_e1_9_fake_copy_follows_the_schema(self) -> None:
        fake = importlib.import_module("app.providers.text.fake")
        for platform, (lo, _) in TAGS.items():
            m = model(platform)
            copy = m.model_validate_json(fake.CANNED["PostCopy"](m))
            assert len(copy.hashtags) == lo  # type: ignore[attr-defined]
            assert copy.shows_real is True  # type: ignore[attr-defined]
            assert hasattr(copy, "first_comment") == (platform == "instagram")


CASES = [
    (ai, real, shows)
    for ai in ("never", "fallback_only", "allowed")
    for real in (True, False)
    for shows in (True, False)
]


def expected(ai: str, real: bool, shows: bool) -> str:
    if real and (ai != "allowed" or shows):
        return "real"
    if ai == "never" and not real:
        return "none"
    return "generated"


class TestFR_N2:
    @pytest.mark.parametrize(("ai", "real", "shows"), CASES)
    def test_fr_n2_9_plan_visual_table(self, ai: str, real: bool, shows: bool) -> None:
        got = pg().plan_visual(ai, shows, real)
        source = got[0] if isinstance(got, tuple) else getattr(got, "source", got)
        want = expected(ai, real, shows)
        if want == "real":
            assert source not in ("generated", "none")
        else:
            assert source == want
        reason = got[1] if isinstance(got, tuple) else getattr(got, "reason", None)
        if reason is not None:
            assert isinstance(reason, str) and reason


def prompt_inputs() -> tuple[Any, ...]:
    """A profile, guide, saved-strategy fields and slot for build_post_prompt, without a DB."""
    brands = importlib.import_module("app.domain.brands")
    fake = importlib.import_module("app.providers.text.fake")
    prof = brands.BrandProfile.model_validate(json.loads(fake.CANNED["BrandProfile"]))
    fields = importlib.import_module("app.services.strategy.strategies").propose(prof)
    guide = importlib.import_module("app.services.strategy.verticals").guide_for("restaurant")
    slot = importlib.import_module("app.domain.calendar").CalendarSlot(
        platform="instagram",
        starts_at=datetime(2026, 11, 12, 10, tzinfo=UTC),
        pillar="Menu hero",
        format="image",
        idea="Tonkotsu, 18 hours in the pot",
        why_now="First cold week",
    )
    return prof, guide, fields, slot, UTC


class TestFR_G3:
    def test_fr_g3_19_prompt_takes_optional_feedback_and_omits_it_by_default(self) -> None:
        params = list(inspect.signature(pg().build_post_prompt).parameters.values())
        assert params[5].default is None
        for prompt in (
            pg().build_post_prompt(*prompt_inputs()),
            pg().build_post_prompt(*prompt_inputs(), None),
        ):
            data = json.loads(prompt.removeprefix(pg().POST_PROMPT_HEADER))
            assert "rejected" not in data
            assert data["post"]["idea"] == "Tonkotsu, 18 hours in the pot"


# FR-E4: hook_on_image, the overlay spec and the placements.
def overlay_mod() -> Any:
    return importlib.import_module("app.services.overlay")


def brand_profile(colours: list[str]) -> Any:
    brands = importlib.import_module("app.domain.brands")
    fake = importlib.import_module("app.providers.text.fake")
    data = json.loads(fake.CANNED["BrandProfile"])
    data["colours"]["value"] = colours
    return brands.BrandProfile.model_validate(data)


def post_copy(hook: str, on_image: bool = True) -> Any:
    return model("instagram")(**{**valid("instagram"), "hook": hook, "hook_on_image": on_image})


def base_asset(**kw: Any) -> Any:
    return importlib.import_module("app.domain.assets").Asset(**kw)


def spec_for(
    hook: str,
    colours: list[str],
    on_image: bool = True,
    focal: tuple[float | None, float | None] = (None, None),
    brand_bar: bool = True,
) -> Any:
    return pg().overlay_spec(
        brand_profile(colours),
        post_copy(hook, on_image),
        "instagram_feed",
        base_asset(focal_x=focal[0], focal_y=focal[1]),
        b"image bytes",
        brand_bar=brand_bar,
    )


# Text the bundled face draws: the headline stays. Text it can't draw: the bar alone, or no overlay.
DRAWN = ["Fresh bread daily", "don’t miss it", "Sale ends Friday…", "x" * 80, " Sale 10% "]
NOT_DRAWN = [
    "Café",
    "Open late — today",
    "Sale \U0001f389",
    "今日セール",
    "Only €5",
]
TOO_LONG = "a" * 81
BLANK = "   "
COLOUR = "#1A73E8"


class TestFR_E4:
    @pytest.mark.parametrize("platform", list(LIMITS))
    def test_fr_e4_15_hook_on_image_is_required(self, platform: str) -> None:
        data = valid(platform)
        del data["hook_on_image"]
        with pytest.raises(ValidationError):
            model(platform)(**data)
        schema = to_strict_json_schema(model(platform))
        assert "hook_on_image" in schema["required"]
        assert schema["properties"]["hook_on_image"]["type"] == "boolean"
        assert "maxLength" not in json.dumps(schema)
        assert "minLength" not in json.dumps(schema)

    def test_fr_e4_15_fake_copy_sets_it_and_its_hook_can_be_drawn(self) -> None:
        fake = importlib.import_module("app.providers.text.fake")
        for platform in LIMITS:
            m = model(platform)
            copy: Any = m.model_validate_json(fake.CANNED["PostCopy"](m))
            assert copy.hook_on_image is True
            assert overlay_mod().can_render(copy.hook)

    def test_fr_e4_15_the_system_prompt_explains_hook_on_image(self) -> None:
        assert "hook_on_image" in pg().POST_SYSTEM
        assert "plain letters" in pg().POST_SYSTEM

    def test_fr_e4_14_placements_match_platform_aspect(self) -> None:
        placements = pg().OVERLAY_PLACEMENTS
        assert placements == {
            "instagram": "instagram_feed",
            "facebook": "facebook_feed",
            "gbp": "google_business",
        }
        for platform, placement in placements.items():
            w, h = overlay_mod().SAFE_ZONES[placement].size
            aspect_w, aspect_h = (int(n) for n in pg().PLATFORM_RULES[platform].aspect.split(":"))
            assert w * aspect_h == h * aspect_w, platform

    @pytest.mark.parametrize("hook", DRAWN)
    def test_fr_e4_4_a_drawable_hook_is_the_headline(self, hook: str) -> None:
        assert overlay_mod().can_render(hook)
        spec = spec_for(hook, [COLOUR])
        assert (spec.template, spec.headline, spec.colour) == ("band", hook.strip(), COLOUR)
        assert spec_for(hook, []).template == "caption"

    @pytest.mark.parametrize("hook", [*NOT_DRAWN, TOO_LONG, BLANK])
    def test_fr_e4_4_an_undrawable_hook_is_no_headline(self, hook: str) -> None:
        if hook not in (TOO_LONG, BLANK):
            assert not overlay_mod().can_render(hook)
        spec = spec_for(hook, [COLOUR])
        assert (spec.template, spec.headline, spec.colour) == ("band", None, COLOUR)
        assert spec_for(hook, []) is None

    def test_fr_e4_4_template_follows_the_colour_and_the_flag(self) -> None:
        on = spec_for("Sale ends Friday", [COLOUR, "#FF0000"])
        assert (on.template, on.headline, on.colour) == ("band", "Sale ends Friday", COLOUR)
        off = spec_for("Sale ends Friday", [COLOUR], on_image=False)
        assert (off.template, off.headline, off.colour) == ("band", None, COLOUR)
        caption = spec_for("Sale ends Friday", [])
        assert (caption.template, caption.headline, caption.colour) == (
            "caption",
            "Sale ends Friday",
            None,
        )
        assert spec_for("Sale ends Friday", [], on_image=False) is None

    @pytest.mark.parametrize("colours", [[COLOUR, "#FF0000"], []])
    def test_fr_e4_brand_bar_off_never_uses_the_colour(self, colours: list[str]) -> None:
        caption = spec_for("Sale ends Friday", colours, brand_bar=False)
        assert (caption.template, caption.headline, caption.colour) == (
            "caption",
            "Sale ends Friday",
            None,
        )
        assert spec_for("Sale ends Friday", colours, on_image=False, brand_bar=False) is None
        assert spec_for("Café", colours, brand_bar=False) is None

    def test_fr_e4_4_the_spec_carries_the_placement_image_and_the_focal_point(self) -> None:
        spec = spec_for("Sale", [COLOUR], focal=(0.2, 0.5))
        assert (spec.placement, spec.image) == ("instagram_feed", b"image bytes")
        assert spec.focal == (0.2, 0.5)
        assert (spec.logo, spec.font) == (None, None)
        for one in ((0.2, None), (None, 0.5), (None, None)):
            assert spec_for("Sale", [COLOUR], focal=one).focal is None

    def test_fr_e4_16_claude_md_documents_the_overlay_step(self) -> None:
        text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")

        def entry(start: str) -> str:
            i = text.index(start)
            return text[i : text.find("\n- ", i + 1)]

        overlay = entry("- `apps/api/app/services/overlay.py`")
        for needle in (
            "draft()",
            "create_overlaid",
            "OVERLAY_PLACEMENTS",
            "`overlay`",
            "provenance",
            "band",
            "caption",
        ):
            assert needle in overlay, needle
        assert "hook_on_image" in entry("- Posts (FR-E1")


def test_fr_e1_a_long_profile_list_leaves_room_for_the_posts_own_hashtags() -> None:
    merge = pg().merge_hashtags
    brand = ["#one", "not a tag", "two", "three", "four", "five", "six"]
    assert merge("instagram", brand, ["offer", "Niche", "broad"]) == [
        "one", "two", "offer", "Niche", "broad",
    ]  # fmt: skip
    assert merge("instagram", brand, ["ONE", "niche"]) == ["one", "two", "niche", "three", "four"]
    assert merge("gbp", brand, []) == []
