"""Job handlers by type. A handler must be idempotent (NFR-R1) and call ctx.raise_if_cancelled()
between steps (FR-K3)."""

from collections.abc import Awaitable, Callable
from typing import Any

from app.workers.handlers import (
    asset_alt_text,
    asset_improve,
    autopilot_notice,
    calendar_generation,
    crawl,
    digest,
    manual_profile,
    metrics_pull,
    noop,
    photo_repick,
    post_alternatives,
    post_generation,
    post_regeneration,
    publish,
    publish_notice,
    review_check,
    slot_idea,
    strategy_pillars,
    video_render,
    voice_import,
    voice_samples,
    webhook_delivery,
    weekly_learnings,
    workspace_export,
)
from app.workers.queue import JobContext

Handler = Callable[[JobContext, dict[str, Any]], Awaitable[dict[str, Any] | None]]

HANDLERS: dict[str, Handler] = {
    "noop": noop.run,
    "crawl": crawl.run,
    "manual_profile": manual_profile.run,
    "strategy_pillars": strategy_pillars.run,
    "calendar_generation": calendar_generation.run,
    "slot_idea": slot_idea.run,
    "post_generation": post_generation.run,
    "post_alternatives": post_alternatives.run,
    "review_check": review_check.run,
    "post_regeneration": post_regeneration.run,
    "publish": publish.run,
    "digest": digest.run,
    "publish_notice": publish_notice.run,
    "autopilot_notice": autopilot_notice.run,
    "metrics_pull": metrics_pull.run,
    "video_render": video_render.run,
    "photo_repick": photo_repick.run,
    "voice_import": voice_import.run,
    "voice_samples": voice_samples.run,
    "asset_alt_text": asset_alt_text.run,
    "asset_improve": asset_improve.run,
    "weekly_learnings": weekly_learnings.run,
    "webhook_delivery": webhook_delivery.run,
    "workspace_export": workspace_export.run,
    "workspace_export_cleanup": workspace_export.cleanup,
}
