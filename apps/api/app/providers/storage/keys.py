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
_ASSET = rf"asset/{_UUID}\.({'|'.join(CONTENT_TYPES)})"
KEY_RE = re.compile(
    rf"ws/{_UUID}/(brand/{_UUID}/({_ASSET}|export/{_UUID}\.zip)|export/{_UUID}\.zip)"
)


def asset_key(workspace_id: uuid.UUID, brand_id: uuid.UUID, asset_id: uuid.UUID, ext: str) -> str:
    for value in (workspace_id, brand_id, asset_id):
        if not isinstance(value, uuid.UUID):
            raise TypeError("storage key ids must be uuid.UUID")
    if ext not in CONTENT_TYPES:
        raise InvalidKey("unsupported extension")
    return f"ws/{workspace_id}/brand/{brand_id}/asset/{asset_id}.{ext}"


def export_key(workspace_id: uuid.UUID, brand_id: uuid.UUID, post_variant_id: uuid.UUID) -> str:
    """Where ExportPublisher stores a variant's ZIP (FR-H2); zip is never an asset extension."""
    for value in (workspace_id, brand_id, post_variant_id):
        if not isinstance(value, uuid.UUID):
            raise TypeError("storage key ids must be uuid.UUID")
    return f"ws/{workspace_id}/brand/{brand_id}/export/{post_variant_id}.zip"


def workspace_export_key(workspace_id: uuid.UUID, export_id: uuid.UUID) -> str:
    """Where a workspace export (FR-L5) is stored; `export_id` is its job's id."""
    for value in (workspace_id, export_id):
        if not isinstance(value, uuid.UUID):
            raise TypeError("storage key ids must be uuid.UUID")
    return f"ws/{workspace_id}/export/{export_id}.zip"


def validate_key(key: str) -> str:
    if not KEY_RE.fullmatch(key):
        raise InvalidKey("invalid storage key")
    return key


def content_type_for(key: str) -> str:
    ext = validate_key(key).rsplit(".", 1)[1]
    return "application/zip" if ext == "zip" else CONTENT_TYPES[ext]
