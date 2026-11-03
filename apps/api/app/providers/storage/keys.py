"""Storage keys come from ids only (FR-C1, NFR-S2), never from a name a user supplied."""

import re
import uuid

from app.providers.storage.base import InvalidKey

# Extension -> served content type; the only extensions a key may have.
CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mov": "video/quicktime",
    "woff2": "font/woff2",
    "ttf": "font/ttf",
    "otf": "font/otf",
}

_UUID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
KEY_RE = re.compile(rf"ws/{_UUID}/brand/{_UUID}/asset/{_UUID}\.({'|'.join(CONTENT_TYPES)})")


def asset_key(workspace_id: uuid.UUID, brand_id: uuid.UUID, asset_id: uuid.UUID, ext: str) -> str:
    for value in (workspace_id, brand_id, asset_id):
        if not isinstance(value, uuid.UUID):
            raise TypeError("storage key ids must be uuid.UUID")
    if ext not in CONTENT_TYPES:
        raise InvalidKey("unsupported extension")
    return f"ws/{workspace_id}/brand/{brand_id}/asset/{asset_id}.{ext}"


def validate_key(key: str) -> str:
    if not KEY_RE.fullmatch(key):
        raise InvalidKey("invalid storage key")
    return key


def content_type_for(key: str) -> str:
    return CONTENT_TYPES[validate_key(key).rsplit(".", 1)[1]]
