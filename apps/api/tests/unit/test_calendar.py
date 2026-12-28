import importlib
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import holidays
import pytest
from dateutil.zoneinfo import get_zonefile_instance
from pydantic import ValidationError

from app.domain.strategy import Cadence, Mix, Pillar, StrategyFields

LONDON = get_zonefile_instance().get("Europe/London")
MON = date(2027, 1, 11)


def fake_mod() -> Any:
    return importlib.import_module("app.providers.text.fake")


def cal() -> Any:
    return importlib.import_module("app.services.strategy.calendar")


def canned_pillars() -> list[Pillar]:
    dom = importlib.import_module("app.domain.strategy")
    out: list[Pillar] = dom.ContentPillars.model_validate_json(
        fake_mod().CANNED["ContentPillars"]
    ).pillars
    return out


def default_fields() -> StrategyFields:
    brands = importlib.import_module("app.domain.brands")
    profile = brands.BrandProfile.model_validate(json.loads(fake_mod().CANNED["BrandProfile"]))
    strategies = importlib.import_module("app.services.strategy.strategies")
    f: StrategyFields = strategies.propose(profile)
    return f.model_copy(update={"pillars": canned_pillars()})


def fields(cadence: dict[str, Cadence], n_pillars: int = 4) -> StrategyFields:
    return StrategyFields.model_validate(
        {
            "objective": "awareness",
            "cadence": {k: v.model_dump() for k, v in cadence.items()},
            "pillars": [{"name": f"P{i}", "angles": ["a"]} for i in range(n_pillars)],
            "languages": ["en"],
            "mix": Mix(images=60, carousels=20, videos=20).model_dump(),
            "campaign_starts_on": None,
            "campaign_ends_on": None,
        }
    )


def manual(days: list[str], time: str = "18:00", per_week: int = 7) -> Cadence:
    return Cadence.model_validate({"per_week": per_week, "auto": False, "days": days, "time": time})


def auto(per_week: int) -> Cadence:
    return Cadence(per_week=per_week, auto=True, days=[], time="18:00")


def plan(
    f: StrategyFields,
    start: date,
    weeks: int,
    tz: str = "Europe/London",
    country: Any = None,
    region: Any = None,
) -> list[Any]:
    out: list[Any] = cal().plan(f, start, weeks, timezone=tz, country=country, region=region)
    return out


def local(s: Any) -> datetime:
    out: datetime = s.starts_at.astimezone(LONDON)
    return out


def utc(y: int, m: int, d: int, h: int = 0, mi: int = 0) -> datetime:
    return datetime(y, m, d, h, mi, tzinfo=UTC)


class TestFR_D3:
    def test_fr_d3_1_default_plan(self) -> None:
        f = default_fields()
        slots = plan(f, MON, 4)
        assert len(slots) == 16
        shape = {(s.platform, local(s).weekday(), local(s).strftime("%H:%M")) for s in slots}
        assert shape == {
            ("instagram", 1, "18:00"),
            ("instagram", 4, "18:00"),
            ("facebook", 3, "19:00"),
            ("gbp", 3, "12:00"),
        }
        for p in {s.platform for s in slots}:
            ts = sorted(s.starts_at for s in slots if s.platform == p)
            assert all(b - a >= timedelta(hours=2) for a, b in zip(ts, ts[1:], strict=False))
        by_day: dict[date, set[str]] = {}
        for s in slots:
            by_day.setdefault(local(s).date(), set()).add(s.pillar)
        for d, used in by_day.items():
            assert not used & by_day.get(d + timedelta(days=1), set())
        assert all(s.format == "image" for s in slots if s.platform == "gbp")
        rest = [s for s in slots if s.platform != "gbp"]
        for fmt, share in (("image", 60), ("carousel", 20), ("video", 20)):
            assert abs(sum(s.format == fmt for s in rest) - share * 12 / 100) <= 1
        assert plan(f, MON, 4) == slots

    def test_fr_d3_2_manual_cadence_posts_on_first_listed_days(self) -> None:
        f = fields({"instagram": manual(["mon", "wed"], "09:15", per_week=1)})
        slots = plan(f, MON, 4)
        assert len(slots) == 4
        got = [(local(s).weekday(), local(s).strftime("%H:%M")) for s in slots]
        assert got == [(0, "09:15")] * 4

    def test_fr_d3_2_daily_cadence_never_repeats_a_pillar_on_one_day(self) -> None:
        plats = ["instagram", "facebook", "gbp", "linkedin"]
        slots = plan(fields({p: auto(7) for p in plats}), MON, 2)
        by_day: dict[date, list[str]] = {}
        for s in slots:
            by_day.setdefault(local(s).date(), []).append(s.pillar)
        assert len(by_day) == 14
        assert all(len(v) == len(set(v)) for v in by_day.values())

    def test_fr_d3_1_no_pillar_repeat_across_a_window_boundary(self) -> None:
        f = fields({"instagram": auto(7)})
        alone = plan(f, MON, 1)
        assert (alone[0].pillar, alone[-1].pillar) == ("P0", "P2")
        before, after = MON - timedelta(days=1), MON + timedelta(days=7)
        seeded = cal().plan(
            f,
            MON,
            1,
            timezone="Europe/London",
            country=None,
            region=None,
            nearby=[(before, "P0"), (after, "P2")],
        )
        assert seeded[0].pillar != "P0"
        assert seeded[-1].pillar != "P2"

    def test_fr_d3_7_output_model_is_strict_and_canned_validates(self) -> None:
        from openai.lib._pydantic import to_strict_json_schema

        c = cal()
        model = c.ideas_model(16)
        assert model.__name__ == "CalendarIdeas"
        to_strict_json_schema(model)
        canned = fake_mod().CANNED["CalendarIdeas"]
        for n in (1, 16, 40):
            m = c.ideas_model(n)
            assert len(m.model_validate_json(canned(m)).ideas) == n
        with pytest.raises(ValidationError):
            c.ideas_model(2).model_validate(
                {"ideas": [{"idea": "a", "why_now": "b", "offer": None, "weather": False}]}
            )


class TestFR_D6:
    def test_fr_d6_holiday_pulls_nearest_auto_slot(self) -> None:
        f = default_fields()
        start = date(2027, 5, 3)
        slots = plan(f, start, 1, country="GB")
        ig = [s for s in slots if s.platform == "instagram"]
        assert [(local(s).date(), local(s).strftime("%H:%M")) for s in ig] == [
            (start, "18:00"),
            (date(2027, 5, 7), "18:00"),
        ]
        assert ig[0].holiday == holidays.country_holidays("GB", years=2027)[start]
        assert all(s.holiday is None for s in slots if s is not ig[0])
        assert start not in {local(s).date() for s in plan(f, start, 1)}

    def test_fr_d6_manual_cadence_never_moves(self) -> None:
        f = fields({"instagram": manual(["tue"], per_week=1)})
        slots = plan(f, date(2027, 5, 3), 1, country="GB")
        assert [local(s).date() for s in slots] == [date(2027, 5, 4)]

    def test_fr_d6_slot_on_a_holiday_is_not_moved(self) -> None:
        slots = plan(default_fields(), date(2026, 12, 21), 1, country="GB")
        xmas = [s for s in slots if local(s).date() == date(2026, 12, 25)]
        assert [s.platform for s in xmas] == ["instagram"]
        assert xmas[0].holiday == holidays.country_holidays("GB", years=2026)[date(2026, 12, 25)]

    def test_fr_d6_season_by_hemisphere(self) -> None:
        f = fields({"instagram": auto(7)})
        jan = date(2027, 1, 11)
        assert {s.season for s in plan(f, jan, 1, country="GB")} == {"winter"}
        assert {s.season for s in plan(f, jan, 1, "Australia/Sydney", country="AU")} == {"summer"}
        assert {s.season for s in plan(f, jan, 1, "Africa/Windhoek", country="NA")} == {"summer"}

    def test_fr_d6_season_boundaries(self) -> None:
        f = fields({"instagram": auto(7)})
        seasons = {local(s).date(): s.season for s in plan(f, date(2027, 11, 29), 1, country="GB")}
        assert seasons[date(2027, 11, 30)] == "autumn"
        assert seasons[date(2027, 12, 1)] == "winter"


class TestFR_H7:
    def test_fr_h7_spring_forward_keeps_local_time(self) -> None:
        f = fields({"instagram": manual(["sat", "sun"], "18:00", per_week=2)})
        slots = plan(f, date(2027, 3, 22), 1)
        assert [s.starts_at for s in slots] == [utc(2027, 3, 27, 18), utc(2027, 3, 28, 17)]

    def test_fr_h7_gap_time_moves_forward(self) -> None:
        f = fields({"instagram": manual(["sun"], "01:30", per_week=1)})
        assert plan(f, date(2027, 3, 22), 1)[0].starts_at == utc(2027, 3, 28, 1, 30)

    def test_fr_h7_ambiguous_time_takes_first_occurrence(self) -> None:
        f = fields({"instagram": manual(["sun"], "01:30", per_week=1)})
        assert plan(f, date(2027, 10, 25), 1)[0].starts_at == utc(2027, 10, 31, 0, 30)

    def test_fr_h7_daily_cadence_across_both_changes(self) -> None:
        slots = plan(fields({"instagram": auto(7)}), date(2027, 3, 22), 40)
        days = [local(s).date() for s in slots]
        assert len(days) == len(set(days)) == 280
        assert {local(s).strftime("%H:%M") for s in slots} == {"18:00"}

    @pytest.mark.parametrize(
        "body",
        [
            {"timezone": "Mars/Base"},
            {"timezone": "europe/london"},
            {"timezone": "UTC\u0000"},
            {"timezone": None},
            {"country": "gb"},
            {"country": "GBR"},
            {"country": "XX"},
            {"region": "BY"},
            {"country": "GB", "region": "ZZZ"},
            {"surprise": 1},
        ],
    )
    def test_fr_h7_6_brand_settings_reject_bad_values(self, body: dict[str, Any]) -> None:
        model = importlib.import_module("app.api.brands").BrandSettingsIn
        with pytest.raises(ValidationError):
            model.model_validate(body)

    def test_fr_h7_6_brand_settings_accept_good_values(self) -> None:
        model = importlib.import_module("app.api.brands").BrandSettingsIn
        model.model_validate({})
        model.model_validate({"timezone": "Europe/Berlin", "country": "DE", "region": "BY"})
        model.model_validate({"country": None})


class TestFR_D4:
    def _prompt(self, pillar: str, **kw: Any) -> dict[str, Any]:
        brands = importlib.import_module("app.domain.brands")
        profile = brands.BrandProfile.model_validate(json.loads(fake_mod().CANNED["BrandProfile"]))
        guides = importlib.import_module("app.services.strategy.verticals")
        slot = cal().PlannedSlot(
            platform="instagram",
            day=date(2027, 1, 12),
            time="18:00",
            starts_at=utc(2027, 1, 12, 18),
            pillar=pillar,
            format="image",
            holiday=None,
            season="winter",
        )
        f = default_fields()
        prompt = cal().build_calendar_prompt(
            profile, guides.guide_for("restaurant"), f, [slot], **kw
        )
        data, _ = json.JSONDecoder().raw_decode(prompt[prompt.index("{") :])
        out: dict[str, Any] = data
        return out

    def test_fr_d4_9b_the_prompt_has_no_previous_idea_by_default(self) -> None:
        pillar = canned_pillars()[0]
        data = self._prompt(pillar.name)
        assert "previous_idea" not in data
        assert data["slots"][0]["angles"] == pillar.angles

    def test_fr_d4_9b_the_previous_idea_is_a_top_level_key(self) -> None:
        pillar = canned_pillars()[0].name
        data = self._prompt(pillar, previous_idea="Last idea")
        assert data["previous_idea"] == "Last idea"
        assert len(data["slots"]) == 1
        assert {k for k in self._prompt(pillar)} | {"previous_idea"} == set(data)

    def test_fr_d4_9b_previous_idea_is_keyword_only_and_defaults_to_none(self) -> None:
        import inspect

        param = inspect.signature(cal().build_calendar_prompt).parameters["previous_idea"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY
        assert param.default is None

    def test_fr_d4_9b_a_pillar_that_left_the_strategy_builds_with_no_angles(self) -> None:
        data = self._prompt("A pillar nobody saved")
        assert data["slots"][0]["pillar"] == "A pillar nobody saved"
        assert data["slots"][0]["angles"] == []
