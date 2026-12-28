"""The weather outlook the calendar plans with (FR-D6)."""

from abc import ABC, abstractmethod
from datetime import date

from app.core.errors import AppError

DAYS = 14  # how far an outlook reaches, today included


class WeatherError(AppError):
    """No outlook right now. Never carries the place or the API key."""

    def __init__(self, code: str) -> None:
        super().__init__(f"weather_{code}", 502, "The weather service didn't answer as expected.")


class WeatherProvider(ABC):
    @abstractmethod
    async def outlook(self, place: str, country: str | None) -> dict[date, str]:
        """What to expect per local day, such as "Rain, 8 to 12 °C", for up to DAYS days from
        today; {} for a place the provider doesn't know. Raises WeatherError."""
