"""ExportPublisher (FR-H2): a ZIP of caption, settings and media for manual posting. The same
post always gives the same bytes, so publishing again is harmless."""

import io
import json
import uuid
import zipfile
from typing import Any

from app.domain.strategy import Platform
from app.providers.publishers.base import (
    PostMetrics,
    PostSpec,
    Publisher,
    PublishError,
    PublishResult,
)
from app.providers.storage.base import ObjectNotFound, Storage
from app.providers.storage.keys import export_key

EPOCH = (1980, 1, 1, 0, 0, 0)  # a fixed member date, so rewrites are byte-identical


def _unavailable() -> PublishError:
    """A storage or connection error: retried on the publish schedule (FR-H4)."""
    return PublishError("storage_unavailable", "The export storage is unavailable.", True)


class ExportPublisher(Publisher):
    supports_idempotency = True
    publishes_ahead = True  # the owner gets the ZIP before the slot time

    def __init__(self, storage: Storage) -> None:
        self.storage = storage

    async def validate(self, spec: PostSpec) -> list[str]:
        return []

    async def publish(self, spec: PostSpec, idempotency_key: str) -> PublishResult:
        names = [
            f"media-{n}.{m.ext}" if spec.slides else f"media.{m.ext}"
            for n, m in enumerate(spec.all_media, 1)
        ]
        settings: dict[str, Any] = {
            "platform": spec.platform,
            "publish_at": spec.scheduled_for.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "first_comment": spec.first_comment,
            "link": spec.link,
            "alt_text": spec.alt_text,
            "ai_generated": spec.ai_generated,
        }
        if spec.slides:
            settings["media"] = names  # the order to post them in
        members = [
            ("caption.txt", spec.caption.encode(), zipfile.ZIP_DEFLATED),
            ("post.json", json.dumps(settings, ensure_ascii=False).encode(), zipfile.ZIP_DEFLATED),
        ]
        for name, media in zip(names, spec.all_media, strict=True):
            try:
                data = await self.storage.get(media.key)
            except ObjectNotFound:
                raise PublishError(
                    "media_missing", "The post's image is missing from storage.", retryable=False
                ) from None
            except Exception as exc:
                raise _unavailable() from exc
            members.append((name, data, zipfile.ZIP_STORED))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            for name, data, compress_type in members:
                info = zipfile.ZipInfo(name, date_time=EPOCH)
                info.compress_type = compress_type
                zf.writestr(info, data)
        key = export_key(spec.workspace_id, spec.brand_id, spec.post_variant_id)
        try:
            await self.storage.put(key, buffer.getvalue())
        except Exception as exc:
            raise _unavailable() from exc
        return PublishResult(None, None, key)

    async def fetch_metrics(
        self,
        remote_id: str,
        *,
        brand_id: uuid.UUID,
        platform: Platform,
        aggregator_profile_key: bytes | None,
    ) -> PostMetrics | None:
        return None
