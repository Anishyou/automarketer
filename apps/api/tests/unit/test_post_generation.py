import importlib
import inspect
import json
from datetime import UTC, datetime
from typing import Any

import pytest
from openai.lib._pydantic import to_strict_json_schema
from pydantic import BaseModel, ValidationError

LIMITS = {"instagram": 2200, "facebook": 63206, "gbp": 1500, "linkedin": 3000}
TAGS = {"instagram": (5, 15), "facebook": (5, 15), "gbp": (0, 0), "linkedin": (5, 15)}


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
    }
    if platform == "instagram":
        out["first_comment"] = "f" * 500
    return out


def valid(platform: str) -> dict[str, Any]:
    out = worst(platform)
    out["body"] = "A short body.\nWith a second line.\tand a tab"
    out["hashtags"] = [f"tag{i}" for i in range(TAGS[platform][0])]
    return out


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
        assert len(params) == 6
        assert params[5].default is None
        for prompt in (
            pg().build_post_prompt(*prompt_inputs()),
            pg().build_post_prompt(*prompt_inputs(), None),
        ):
            data = json.loads(prompt.removeprefix(pg().POST_PROMPT_HEADER))
            assert "rejected" not in data
            assert data["post"]["idea"] == "Tonkotsu, 18 hours in the pot"
