"""The weather with PROVIDERS=fake: sun, clouds and rain in turn, the same for every place."""

from datetime import UTC, date, datetime, timedelta

from app.providers.weather.base import DAYS, WeatherProvider

OUTLOOKS = ("Sunny, 14 to 21 °C", "Cloudy, 11 to 16 °C", "Rain, 8 to 12 °C")


class FakeWeatherProvider(WeatherProvider):
    def __init__(self) -> None:
        self.asked: list[tuple[str, str | None]] = []

    async def outlook(self, place: str, country: str | None) -> dict[date, str]:
        self.asked.append((place, country))
        days = [datetime.now(UTC).date() + timedelta(days=n) for n in range(DAYS)]
        return {d: OUTLOOKS[d.toordinal() % len(OUTLOOKS)] for d in days}
