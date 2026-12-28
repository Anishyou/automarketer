"""The "video_render" job (FR-E2, FR-F1, FR-F8): a slideshow of a video post's real photos, or the
one-photo fallback."""

import uuid
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from app.core.safe_http import SafeHttpClient
from app.core.settings import get_settings
from app.domain.strategy import Platform
from app.domain.video import VideoScript
from app.providers.publishers import build_publishers
from app.providers.publishers.base import Publisher
from app.providers.registry import ProviderRegistry, build_registry
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.providers.video import build_video
from app.providers.video.base import VideoProvider
from app.services import video_render
from app.workers.queue import JobContext


class RenderPayload(BaseModel):
    post_id: uuid.UUID
    version: int  # the post's version when the job was queued; any other makes it skip
    avoid: list[uuid.UUID] = []  # photos the render leaves out (a bad_image reject's old scenes)
    script: VideoScript | None = None  # a reviewer's; None: the job writes one


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    registry: ProviderRegistry | None = None,
    storage: Storage | None = None,
    client: SafeHttpClient | None = None,
    publishers: Mapping[Platform, Publisher] | None = None,
    video: VideoProvider | None = None,
) -> dict[str, Any]:
    p = RenderPayload.model_validate(payload)
    storage = storage or build_storage(get_settings())
    if publishers is None:
        publishers = build_publishers(get_settings(), storage)
    http = client or SafeHttpClient()
    try:
        return await video_render.render(
            ctx.queue.engine,
            registry or build_registry(get_settings(), ctx.queue.engine),
            storage,
            http,
            video or build_video(get_settings()),
            workspace_id=ctx.workspace_id,
            post_id=p.post_id,
            version=p.version,
            avoid=p.avoid,
            script=p.script,
            ctx=ctx,
            publishers=publishers,
        )
    finally:
        if client is None:
            await http.aclose()
