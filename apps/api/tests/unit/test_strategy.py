import importlib
import json
from typing import Any

import pytest
from pydantic import ValidationError


def fake_mod() -> Any:
    return importlib.import_module("app.providers.text.fake")


def dom() -> Any:
    return importlib.import_module("app.domain.strategy")


def profile(**changes: Any) -> Any:
    data = json.loads(fake_mod().CANNED["BrandProfile"])
    for k, v in changes.items():
        data[k]["value"] = v
    return importlib.import_module("app.domain.brands").BrandProfile.model_validate(data)


def propose(p: Any) -> Any:
    return importlib.import_module("app.services.strategy.strategies").propose(p)


def vertical(v: str) -> dict[str, str]:
    return {"vertical": v, "speciality": "x"}


class TestFR_D1:
    def test_fr_d1_1_propose_restaurant_defaults(self) -> None:
        f = propose(profile())
        assert f.objective == "conversions"
        assert {k: (c.per_week, c.auto, c.days, c.time) for k, c in f.cadence.items()} == {
            "instagram": (2, True, [], "18:00"),
            "facebook": (1, True, [], "18:00"),
            "gbp": (1, True, [], "18:00"),
        }
        assert f.languages == ["en"]
        assert (f.mix.images, f.mix.carousels, f.mix.videos) == (60, 20, 20)
        assert f.pillars == []
        assert f.campaign_starts_on is None
        assert f.campaign_ends_on is None

    def test_fr_d1_1_no_locations_means_no_gbp(self) -> None:
        assert set(propose(profile(locations=[])).cadence) == {"instagram", "facebook"}

    @pytest.mark.parametrize(
        ("v", "objective"),
        [
            ("nightlife", "awareness"),
            ("zzz-unknown", "awareness"),
            ("salon", "leads"),
            ("events", "leads"),
        ],
    )
    def test_fr_d1_1_objective_by_vertical(self, v: str, objective: str) -> None:
        assert propose(profile(industry=vertical(v))).objective == objective

    @pytest.mark.parametrize(
        ("langs", "expected"),
        [
            (["EN", "en", "English", "de-AT"], ["en", "de-AT"]),
            ([], ["en"]),
            (["de-AT", "de-at", "EN-us", "en-US"], ["de-AT", "en-us"]),
        ],
    )
    def test_fr_d1_1_languages(self, langs: list[str], expected: list[str]) -> None:
        assert propose(profile(languages=langs)).languages == expected

    def test_fr_d1_1_propose_is_deterministic(self) -> None:
        assert propose(profile()) == propose(profile())


def pillars(n: int = 4) -> list[dict[str, Any]]:
    return [{"name": f"Pillar {i}", "angles": ["An angle"]} for i in range(n)]


def body(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "objective": "awareness",
        "cadence": {"instagram": {"per_week": 2, "auto": True, "days": [], "time": "18:00"}},
        "pillars": pillars(),
        "languages": ["en"],
        "mix": {"images": 60, "carousels": 20, "videos": 20},
        "campaign_starts_on": None,
        "campaign_ends_on": None,
        "autopilot": False,
    }
    return {**base, **changes}


def cad(**changes: Any) -> dict[str, Any]:
    return {"instagram": {"per_week": 2, "auto": True, "days": [], "time": "18:00", **changes}}


def with_extra(**pillar: Any) -> list[dict[str, Any]]:
    return [*pillars(3), {"name": "Zed", "angles": ["a"], **pillar}]


BAD: dict[str, dict[str, Any]] = {
    "no_platform": {"cadence": {}},
    "manual_no_days": {"cadence": cad(auto=False)},
    "per_week_0": {"cadence": cad(per_week=0)},
    "per_week_8": {"cadence": cad(per_week=8)},
    "time_24": {"cadence": cad(time="24:00")},
    "three_pillars": {"pillars": pillars(3)},
    "seven_pillars": {"pillars": pillars(7)},
    "dup_names": {
        "pillars": [
            *pillars(2),
            {"name": "Offers", "angles": ["a"]},
            {"name": "offers", "angles": ["a"]},
        ]
    },
    "no_angle": {"pillars": with_extra(angles=[])},
    "six_angles": {"pillars": with_extra(angles=["a"] * 6)},
    "long_name": {"pillars": with_extra(name="n" * 41)},
    "mix_110": {"mix": {"images": 70, "carousels": 20, "videos": 20}},
    "no_language": {"languages": []},
    "language_english": {"languages": ["English"]},
    "language_case_duplicate": {"languages": ["en-GB", "en-gb"]},
    "end_before_start": {"campaign_starts_on": "2026-12-02", "campaign_ends_on": "2026-12-01"},
    "unknown_key": {"surprise": 1},
    "nul_name": {"pillars": with_extra(name="a\u0000b")},
    "esc_name": {"pillars": with_extra(name="a\u001bb")},
    "nul_angle": {"pillars": with_extra(angles=["a\u0000b"])},
    "esc_angle": {"pillars": with_extra(angles=["a\u001bb"])},
}


class TestFR_D1_Model:
    def test_fr_d1_4_valid_body_is_accepted(self) -> None:
        assert dom().StrategyIn.model_validate(body()).autopilot is False

    @pytest.mark.parametrize("changes", BAD.values(), ids=BAD.keys())
    def test_fr_d1_4_invalid_body_is_refused(self, changes: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            dom().StrategyIn.model_validate(body(**changes))


class TestFR_D2:
    def test_fr_d2_content_pillars_strict_schema(self) -> None:
        from openai.lib._pydantic import to_strict_json_schema

        cp = dom().ContentPillars
        to_strict_json_schema(cp)
        out = cp.model_validate_json(fake_mod().CANNED["ContentPillars"])
        assert len(out.pillars) == 5

    def test_fr_d2_content_pillars_refuse_three_and_duplicates(self) -> None:
        cp = dom().ContentPillars
        with pytest.raises(ValidationError):
            cp.model_validate({"pillars": pillars(3)})
        dup = [
            *pillars(2),
            {"name": "OFFERS", "angles": ["a"]},
            {"name": "offers", "angles": ["a"]},
        ]
        with pytest.raises(ValidationError):
            cp.model_validate({"pillars": dup})
