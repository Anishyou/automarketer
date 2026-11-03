"""The Storage interface (FR-C5, NFR-P4). Every method validates the key before any I/O."""

from abc import ABC, abstractmethod

MAX_EXPIRES_IN = 604800  # 7 days, the SigV4 maximum


class InvalidKey(ValueError):
    """The key is not an id-derived asset key (NFR-S2)."""


class ObjectNotFound(LookupError):
    """No object is stored under the key."""


def check_expires_in(expires_in: int) -> None:
    if not 1 <= expires_in <= MAX_EXPIRES_IN:
        raise ValueError(f"expires_in must be between 1 and {MAX_EXPIRES_IN} seconds")


class Storage(ABC):
    @abstractmethod
    async def put(self, key: str, data: bytes) -> None: ...

    @abstractmethod
    async def get(self, key: str) -> bytes:
        """Raises ObjectNotFound for a missing key."""

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Does nothing if the object is missing."""

    @abstractmethod
    async def signed_url(self, key: str, expires_in: int = 900) -> str: ...

    @abstractmethod
    async def check(self) -> None:
        """Raises when the backend is unusable."""
