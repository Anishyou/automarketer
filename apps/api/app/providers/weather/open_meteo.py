"""The weather outlook from Open-Meteo's customer API (its free one is for non-commercial use)."""

import re
from datetime import date
from typing import Annotated, Any
from urllib.parse import urlencode

from pydantic import BaseModel, Field, SecretStr, ValidationError

from app.core.errors import AppError
from app.core.safe_http import SafeHttpClient
from app.providers.weather.base import DAYS, WeatherError, WeatherProvider

GEOCODING = "https://customer-geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://customer-api.open-meteo.com/v1/forecast"
MAX_LOOKUPS = 4  # of an address's parts

# WMO weather codes, each entry up to its last code.
CODES = (
    (1, "Sunny"),
    (3, "Cloudy"),
    (48, "Fog"),
    (67, "Rain"),
    (77, "Snow"),
    (82, "Rain"),
    (86, "Snow"),
    (99, "Thunderstorms"),
)


# Also refuses NaN and infinity.
Celsius = Annotated[float, Field(ge=-90, le=60, allow_inf_nan=False)]


class _Place(BaseModel):
    latitude: float
    longitude: float
    country_code: str | None = None
    feature_code: str = ""
    admin1: str | None = None  # the state or region


class _Places(BaseModel):
    results: list[_Place] = []


class _Daily(BaseModel):
    time: list[date]
    weather_code: list[Annotated[int, Field(ge=0, le=99)] | None]
    temperature_2m_min: list[Celsius | None]
    temperature_2m_max: list[Celsius | None]


class _Forecast(BaseModel):
    daily: _Daily


def place_names(address: str) -> list[str]:
    """What to look up for an address, without house numbers and postal codes: its parts from the
    most exact one, but a first part with a number, so a street, last. "12 High St, London E1 6AN,
    UK" gives London, UK and High St."""
    parts = [p for p in re.split(r"[,;\n]", address) if p.strip()]
    if len(parts) > 1 and re.search(r"\d", parts[0]):
        parts.append(parts.pop(0))
    words = [" ".join(w for w in part.split() if not re.search(r"\d", w)) for part in parts]
    return [w for w in words if len(w) > 1][:MAX_LOOKUPS]


class OpenMeteoProvider(WeatherProvider):
    def __init__(self, api_key: SecretStr, http: SafeHttpClient | None = None) -> None:
        self._key = api_key
        self._http = http

    async def outlook(self, place: str, country: str | None) -> dict[date, str]:
        if self._http is not None:
            return await self._outlook(self._http, place, country)
        async with SafeHttpClient() as http:
            return await self._outlook(http, place, country)

    async def _outlook(
        self, http: SafeHttpClient, place: str, country: str | None
    ) -> dict[date, str]:
        if country is None:
            return {}  # half the world has a Paris
        names = place_names(place)
        for name in names:
            found = await self._get(http, _Places, GEOCODING, {"name": name, "count": 10})
            towns = [
                p
                for p in found.results
                # PPL…: a town. A country or region has no weather of its own.
                if p.feature_code.startswith("PPL") and p.country_code == country
            ]
            if towns:
                # "Athens, Georgia": the one in the region the address names, else the largest.
                town = next((t for t in towns if t.admin1 in names and t.admin1 != name), towns[0])
                break
        else:
            return {}
        query = {
            "latitude": town.latitude,
            "longitude": town.longitude,
            "daily": "weather_code,temperature_2m_min,temperature_2m_max",
            "forecast_days": DAYS,
            "timezone": "auto",
        }
        daily = (await self._get(http, _Forecast, FORECAST, query)).daily
        rows = zip(
            daily.time,
            daily.weather_code,
            daily.temperature_2m_min,
            daily.temperature_2m_max,
            strict=False,
        )
        return {
            day: f"{next((name for last, name in CODES if code <= last), 'Cloudy')}, "
            f"{round(low)} to {round(high)} °C"
            for day, code, low, high in rows
            if code is not None and low is not None and high is not None and low <= high
        }

    async def _get[M: BaseModel](
        self, http: SafeHttpClient, model: type[M], url: str, query: dict[str, Any]
    ) -> M:
        signed = {**query, "apikey": self._key.get_secret_value()}
        try:
            response = await http.get(f"{url}?{urlencode(signed)}", follow_redirects=False)
        except AppError as exc:
            raise WeatherError(exc.code) from None
        if response.status != 200:
            raise WeatherError("refused")
        try:
            return model.model_validate_json(response.content)
        except ValidationError:
            raise WeatherError("invalid_answer") from None
