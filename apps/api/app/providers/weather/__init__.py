"""The weather outlook (FR-D6). build_weather picks the provider from the settings."""

from app.core.settings import Settings
from app.providers.weather.base import WeatherProvider
from app.providers.weather.fake import FakeWeatherProvider
from app.providers.weather.open_meteo import OpenMeteoProvider


def build_weather(settings: Settings) -> WeatherProvider | None:
    """None without a key: calendars are then planned without the weather."""
    if settings.providers == "fake":
        return FakeWeatherProvider()
    return OpenMeteoProvider(settings.weather_api_key) if settings.weather_api_key else None
