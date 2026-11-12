"""Metrics horizons and the derived numbers (FR-I1, FR-I3): pure functions of
app/services/analytics.py. The build's modules are imported at call time."""

import importlib
from datetime import timedelta
from typing import Any, get_args

import pytest

NAMES = [
    "1h",
    "24h",
    "72h",
    "7d",
    "14d",
    "21d",
    "28d",
    "35d",
    "42d",
    "49d",
    "56d",
    "63d",
    "70d",
    "77d",
    "84d",
]
SPANS = [
    timedelta(hours=1),
    timedelta(hours=24),
    timedelta(hours=72),
    timedelta(days=7),
    *(timedelta(days=d) for d in range(14, 85, 7)),
]


def analytics() -> Any:
    return importlib.import_module("app.services.analytics")


def snapshot(*, horizon: str = "1h", **values: Any) -> Any:
    model = importlib.import_module("app.domain.analytics").MetricSnapshot
    fields: dict[str, Any] = {
        k: None for k in ("impressions", "reach", "likes", "comments", "shares", "saves", "clicks")
    }
    return model(horizon=horizon, **(fields | values))


class TestFR_I3:
    # AC 5: horizons
    def test_fr_i1_5_horizons_are_the_fifteen_in_order(self) -> None:
        horizons = analytics().HORIZONS
        assert list(horizons) == NAMES
        assert len(horizons) == 15
        assert list(horizons.values()) == SPANS
        assert horizons["14d"] == timedelta(days=14)
        assert horizons["84d"] == timedelta(days=84)

    def test_fr_i1_5_horizons_literal_matches_the_table(self) -> None:
        horizon = importlib.import_module("app.domain.analytics").Horizon
        assert set(get_args(horizon)) == set(analytics().HORIZONS)

    def test_fr_i1_5_horizons_latest_is_the_last_position_not_the_last_text(self) -> None:
        rows = [snapshot(horizon=h) for h in ("24h", "14d", "1h", "7d")]
        assert analytics().latest(rows).horizon == "14d"
        assert analytics().latest(iter(rows)).horizon == "14d"  # any iterable
        assert (
            analytics().latest([snapshot(horizon="84d"), snapshot(horizon="7d")]).horizon == "84d"
        )

    def test_fr_i1_5_horizons_latest_of_nothing_is_none(self) -> None:
        assert analytics().latest([]) is None

    # Requirement 9: derived numbers
    def test_fr_i3_9_engagements_sum_the_non_null_values(self) -> None:
        a = analytics()
        assert a.engagements(snapshot(likes=10, comments=5)) == 15
        assert a.engagements(snapshot(likes=1, comments=2, shares=3, saves=4)) == 10
        assert a.engagements(snapshot(saves=0)) == 0
        assert a.engagements(snapshot(reach=500, impressions=900, clicks=40, likes=2)) == 2

    def test_fr_i3_9_engagements_is_none_when_all_four_are_null(self) -> None:
        assert analytics().engagements(snapshot(reach=100, impressions=200, clicks=3)) is None

    def test_fr_i3_9_engagement_rate_is_a_four_decimal_fraction(self) -> None:
        a = analytics()
        assert a.engagement_rate(snapshot(reach=200, likes=10, comments=5)) == 0.075
        assert a.engagement_rate(snapshot(reach=3, likes=1)) == 0.3333
        assert a.engagement_rate(snapshot(reach=3, likes=2)) == 0.6667
        assert a.engagement_rate(snapshot(reach=100, likes=0)) == 0.0

    def test_fr_i3_9_engagement_rate_is_not_capped(self) -> None:
        assert analytics().engagement_rate(snapshot(reach=10, likes=25)) == 2.5

    @pytest.mark.parametrize(
        "values",
        [
            {"reach": 0, "likes": 5},
            {"reach": None, "likes": 5},
            {"reach": 100},
            {},
        ],
        ids=["zero_reach", "null_reach", "null_engagements", "all_null"],
    )
    def test_fr_i3_9_engagement_rate_is_none_without_both_numbers(
        self, values: dict[str, Any]
    ) -> None:
        assert analytics().engagement_rate(snapshot(**values)) is None
