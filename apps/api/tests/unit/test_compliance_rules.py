import importlib
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

SHIPPED = Path(__file__).resolve().parents[2] / "app" / "services" / "compliance" / "rules.yaml"

GOOD = """
platforms:
  instagram: {max_hashtags: 15}
  facebook: {max_hashtags: 15}
  gbp: {max_hashtags: 15}
  linkedin: {max_hashtags: 15}
rules:
  - id: r_one
    level: warn
    kind: forbidden
    phrases: ["x"]
    message: Nope.
"""

RULE = "  - {id: r_two, level: warn, kind: forbidden, phrases: [y], message: M}\n"


def gate() -> Any:
    return importlib.import_module("app.services.compliance.gate")


class StubRegistry:
    """Just enough of ProviderRegistry for the gate; no database."""

    async def structured(self, output: Any, **_: Any) -> Any:
        return output.model_validate_json('{"claims": []}')

    async def moderate(self, **_: Any) -> Any:
        return importlib.import_module("app.providers.moderation.base").ModerationResult(False, [])


def profile(vertical: str = "restaurant") -> Any:
    brands = importlib.import_module("app.domain.brands")
    fake = importlib.import_module("app.providers.text.fake")
    data = json.loads(fake.CANNED["BrandProfile"])
    data["industry"]["value"]["vertical"] = vertical
    return brands.BrandProfile.model_validate(data)


async def run(
    text: str, *, vertical: str = "restaurant", platform: str = "facebook", **kw: Any
) -> list[str]:
    flags = await gate().check(
        StubRegistry(),
        None,
        workspace_id=uuid.uuid4(),
        profile=profile(vertical),
        platform=platform,
        text=text,
        **kw,
    )
    return [f.key for f in flags]


def write(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "rules.yaml"
    p.write_text(body)
    return p


class TestFR_E9:
    def test_fr_e9_4_shipped_rules_load(self) -> None:
        loaded = gate().load_rules(SHIPPED)
        rules = loaded.rules if hasattr(loaded, "rules") else loaded["rules"]
        assert rules
        assert {r.level for r in rules} <= {"block", "warn"}

    def test_fr_e9_4_good_temp_file_loads(self, tmp_path: Path) -> None:
        gate().load_rules(write(tmp_path, GOOD))

    @pytest.mark.parametrize(
        "bad",
        [
            GOOD.replace("message: Nope.", "message: Nope.\n    colour: red"),
            GOOD.replace("level: warn", "level: error"),
            GOOD + RULE.replace("r_two", "r_one"),
            GOOD.replace("id: r_one", "id: banned_word"),
            GOOD.replace("kind: forbidden", "kind: forbidden\n    platforms: [tiktok]"),
            GOOD.replace('    phrases: ["x"]\n', "").replace("forbidden", "required"),
            GOOD.replace("kind: forbidden", "kind: ai_label"),
        ],
    )
    def test_fr_e9_4_invalid_rules_raise_value_error(self, tmp_path: Path, bad: str) -> None:
        with pytest.raises(ValueError):  # noqa: PT011
            gate().load_rules(write(tmp_path, bad))

    async def test_fr_e9_5_matching_is_case_insensitive(self) -> None:
        keys = await run("Doors at 10, 18+ ONLY", vertical="nightlife", platform="instagram")
        assert "block:alcohol_age_wording" not in keys

    async def test_fr_e9_5_full_width_text_matches(self) -> None:
        assert "warn:engagement_bait" in await run("ＴＡＧ Ａ ＦＲＩＥＮＤ")

    async def test_fr_e9_5_respects_word_boundaries(self) -> None:
        assert "block:health_cure_claim" not in await run(
            "Fresh manicure today", vertical="salon", platform="instagram"
        )
        assert "block:banned_word" not in await run("Fresh manicure", banned_words=["cure"])
        assert "block:banned_word" in await run("A cure for hunger", banned_words=["cure"])

    async def test_fr_e9_5_metacharacters_are_literal(self) -> None:
        assert "block:banned_word" not in await run("axb and aab", banned_words=["a.b*"])
        assert "block:banned_word" in await run("see a.b* here", banned_words=["a.b*"])

    @pytest.mark.parametrize(
        "body", ["Over 18s only, doors at 10", "An over-18 night", "over 18s welcome", "18s only"]
    )
    async def test_fr_e9_1_age_limit_variants_clear_the_block(self, body: str) -> None:
        keys = await run(body, vertical="nightlife", platform="instagram")
        assert "block:alcohol_age_wording" not in keys

    async def test_fr_e9_5_whitespace_and_format_characters_are_normalised(self) -> None:
        keys = await run("Please drink\nresponsibly", vertical="nightlife", platform="instagram")
        assert "block:alcohol_age_wording" not in keys
        assert "warn:engagement_bait" in await run("Tag  a\u200b\nfriend!")
        assert "block:banned_word" in await run("Big cu\u00adres here", banned_words=["cures"])
        assert "block:banned_word" in await run("Sushi  Co", banned_words=["sushi\tco"])
