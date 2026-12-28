"""The Open-Meteo outlook (FR-D6), on canned answers."""

import json
from datetime import date
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core.safe_http import SafeHttpClient
from app.core.settings import Settings
from app.providers.weather import build_weather
from app.providers.weather.base import WeatherError
from app.providers.weather.fake import FakeWeatherProvider
from app.providers.weather.open_meteo import OpenMeteoProvider, place_names

KEY = "secret-weather-key"
LONDON = {
    "name": "London",
    "latitude": 51.5,
    "longitude": -0.12,
    "country_code": "GB",
    "feature_code": "PPLC",
}
ONTARIO = {**LONDON, "latitude": 42.98, "longitude": -81.23, "country_code": "CA"}
UK = {**LONDON, "name": "United Kingdom", "feature_code": "PCLI"}
DAILY = {
    "time": ["2027-01-05", "2027-01-06", "2027-01-07"],
    "weather_code": [63, 0, None],
    "temperature_2m_min": [7.6, -0.4, None],
    "temperature_2m_max": [12.2, 3.5, None],
}


async def resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def provider(answers: dict[str, Any], seen: list[httpx.URL]) -> OpenMeteoProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        url = request.url.copy_with(host=request.headers["host"])
        seen.append(url)
        found = answers.get(url.params.get("name") or "forecast", {})
        return found if isinstance(found, httpx.Response) else httpx.Response(200, json=found)

    http = SafeHttpClient(
        resolver=resolver, transport=httpx.MockTransport(handler), min_host_interval=0
    )
    return OpenMeteoProvider(SecretStr(KEY), http)


def test_fr_d6_an_address_is_looked_up_by_its_places() -> None:
    assert place_names("12 High St, London E1 6AN, UK") == ["London", "UK", "High St"]
    assert place_names("10115 Berlin, Germany") == ["Germany", "Berlin"]
    assert place_names("Vancouver, Washington, USA") == ["Vancouver", "Washington", "USA"]
    assert place_names("Berlin") == ["Berlin"]
    assert place_names("10115") == []


async def test_fr_d6_the_outlook_is_for_the_town_in_the_brands_country() -> None:
    seen: list[httpx.URL] = []
    weather = provider(
        {
            "UK": {"results": [UK]},
            "London": {"results": [ONTARIO, LONDON]},
            "forecast": {"daily": DAILY},
        },
        seen,
    )
    assert await weather.outlook("12 High St, London E1 6AN, UK", "GB") == {
        date(2027, 1, 5): "Rain, 8 to 12 °C",
        date(2027, 1, 6): "Sunny, 0 to 4 °C",
    }
    assert [u.host for u in seen] == [
        "customer-geocoding-api.open-meteo.com",
        "customer-api.open-meteo.com",
    ]
    assert (seen[-1].params["latitude"], seen[-1].params["forecast_days"]) == ("51.5", "7")
    assert all(u.params["apikey"] == KEY for u in seen)


async def test_fr_d6_an_unknown_place_or_country_has_no_outlook() -> None:
    assert await provider({}, []).outlook("Nowhere", "GB") == {}
    seen: list[httpx.URL] = []
    answers = {"London": {"results": [LONDON]}, "forecast": {"daily": DAILY}}
    assert await provider(answers, seen).outlook("London", None) == {}
    assert seen == []


async def test_fr_d6_the_region_in_the_address_picks_the_town() -> None:
    def town(state: str, latitude: float) -> dict[str, Any]:
        return {**LONDON, "country_code": "US", "admin1": state, "latitude": latitude}

    seen: list[httpx.URL] = []
    answers = {
        "Athens": {"results": [town("Ohio", 39.3), town("Georgia", 33.9)]},
        "Washington": {"results": [town("District of Columbia", 38.9)]},
        "Vancouver": {"results": [town("Washington", 45.6)]},
        "forecast": {"daily": DAILY},
    }
    weather = provider(answers, seen)
    for address, latitude in (
        ("Athens, Georgia, USA", "33.9"),
        ("100 Main St, Vancouver, Washington, USA", "45.6"),
        ("Athens", "39.3"),
    ):
        assert await weather.outlook(address, "US")
        assert seen[-1].params["latitude"] == latitude


@pytest.mark.parametrize("bad", ["NaN", "1e999", "-1e999", "1e300", "61"])
async def test_fr_d6_an_impossible_temperature_is_no_answer(bad: str) -> None:
    body = json.dumps({"daily": DAILY}).replace("12.2", bad)
    answers = {"London": {"results": [LONDON]}, "forecast": httpx.Response(200, text=body)}
    with pytest.raises(WeatherError) as caught:
        await provider(answers, []).outlook("London", "GB")
    assert caught.value.code == "weather_invalid_answer"


async def test_fr_d6_a_day_whose_low_is_above_its_high_is_left_out() -> None:
    daily = {**DAILY, "temperature_2m_min": [30, -0.4, None]}
    answers = {"London": {"results": [LONDON]}, "forecast": {"daily": daily}}
    assert set(await provider(answers, []).outlook("London", "GB")) == {date(2027, 1, 6)}


@pytest.mark.parametrize(
    "answer", [httpx.Response(401, json={}), httpx.Response(200, text="<html>"), {"daily": {}}]
)
async def test_nfr_s6_a_failed_lookup_never_names_the_key(answer: Any) -> None:
    weather = provider({"London": {"results": [LONDON]}, "forecast": answer}, [])
    with pytest.raises(WeatherError) as caught:
        await weather.outlook("London", "GB")
    assert KEY not in repr(caught.value) + str(caught.value.details)
    assert caught.value.code in ("weather_refused", "weather_invalid_answer")


def test_fr_d6_real_calendars_have_weather_only_with_a_key() -> None:
    assert isinstance(build_weather(Settings(providers="fake")), FakeWeatherProvider)
    real = Settings.model_construct(providers="real", weather_api_key=None)
    assert build_weather(real) is None
    real = Settings.model_construct(providers="real", weather_api_key=SecretStr(KEY))
    assert isinstance(build_weather(real), OpenMeteoProvider)
    assert Settings(providers="fake", weather_api_key=SecretStr("")).weather_api_key is None
