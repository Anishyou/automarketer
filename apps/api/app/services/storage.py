"""Serving LocalDiskStorage signed URLs (FR-C5). The signature is the credential."""

from app.core.errors import AppError
from app.providers.storage.base import InvalidKey, ObjectNotFound
from app.providers.storage.keys import content_type_for, validate_key
from app.providers.storage.local import LocalDiskStorage


async def read_signed(
    storage: LocalDiskStorage, key: str, expires: int, sig: str
) -> tuple[bytes, str]:
    """Bytes and content type; one 403 for a bad key, a bad signature or an expired one."""
    try:
        validate_key(key)
    except InvalidKey:
        raise _invalid_signature() from None
    if not storage.verify(key, expires, sig):
        raise _invalid_signature()
    try:
        data = await storage.get(key)
    except ObjectNotFound:
        raise AppError("not_found", 404, "Not found") from None
    return data, content_type_for(key)


def _invalid_signature() -> AppError:
    return AppError("invalid_signature", 403, "This link is invalid or has expired.")
