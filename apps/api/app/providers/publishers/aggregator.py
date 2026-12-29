"""AggregatorPublisher (FR-H8, NFR-C1): Instagram, Facebook, Google Business Profile and LinkedIn
through the publishing partner. A variant without a connected account, or whose media breaks
MEDIA_RULES, is exported instead, as before this publisher existed."""

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass

import structlog

from app.core.security import SecretBox, SecretUnreadable
from app.domain.social_accounts import read_profile_key
from app.domain.strategy import PLATFORM_NAMES, Platform
from app.providers.aggregator.client import AggregatorClient, AggregatorError, post_text
from app.providers.publishers.base import (
    Media,
    PostMetrics,
    PostSpec,
    Publisher,
    PublishError,
    PublishResult,
)
from app.providers.publishers.export import ExportPublisher
from app.providers.storage.base import Storage
from app.services import links
from app.services.post_generation import PLATFORM_RULES

log = structlog.get_logger()

MiB = 1024 * 1024
MEDIA_URL_SECONDS = 3600  # the partner fetches the image while it publishes
IMAGE_TYPES = ("image/jpeg", "image/png")


@dataclass(frozen=True)
class MediaRule:
    ratio: tuple[float, float] | None = None  # width / height, inclusive
    min_side: int | None = None  # px, both sides
    max_bytes: int | None = None
    video_max_bytes: int | None = None  # an MP4's limit; None: no video through the aggregator


MEDIA_RULES: dict[str, MediaRule] = {
    "instagram": MediaRule(ratio=(0.8, 1.91), max_bytes=8 * MiB, video_max_bytes=300 * MiB),
    "facebook": MediaRule(video_max_bytes=1024 * MiB),
    "gbp": MediaRule(min_side=250, max_bytes=5 * MiB),
    "linkedin": MediaRule(max_bytes=5 * MiB, video_max_bytes=500 * MiB),
}

INSTAGRAM_HASHTAGS = 10  # the partner refuses more in the post text (its error 151)
# "#" at the start of a word (not C#m), then a letter, digit, "_" or emoji; "#a#b" is two.
HASHTAGS = re.compile(r"(?<!\w)(?:#[\w\u2600-\u27bf\U0001f000-\U0001faff][^\s#]*)+")

MESSAGES = {
    "account_disconnected": (
        "{name} is no longer connected. Reconnect it in Settings, Social accounts."
    ),
    "media_rejected": "{name} refused the image. Replace it and try again.",
    "text_rejected": "{name} refused the caption. Edit it and try again.",
    "platform_rejected": "{name} refused the post.",
    "rate_limited": "Our publishing partner is busy.",
    "aggregator_auth": "Our publishing partner refused our credentials.",
    "aggregator_unavailable": "Our publishing partner could not be reached.",
    "metrics_unavailable": "{name} has no results for this post.",
    "delete_rejected": "{name} refused to remove the post. Delete it in the {name} app.",
}
UNREADABLE = "This brand's publishing connection can't be read."
# The platforms whose live posts the partner can remove (FR-H6): Instagram's API can't.
UNPUBLISHABLE: frozenset[Platform] = frozenset({"facebook", "gbp", "linkedin"})


def broken_rule(platform: str, media: Media) -> str | None:
    """The MEDIA_RULES rule the media breaks, None when it fits; an unknown dimension skips the
    rules that use it."""
    rule = MEDIA_RULES[platform]
    if media.content_type == "video/mp4":  # the ratio and side rules are for images
        if rule.video_max_bytes is None:
            return "content_type"
        return "max_bytes" if (media.size_bytes or 0) > rule.video_max_bytes else None
    if media.content_type not in IMAGE_TYPES:
        return "content_type"
    w, h = media.width, media.height
    if rule.ratio is not None and w is not None and h:
        low, high = rule.ratio
        if not low <= w / h <= high:
            return "ratio"
    if rule.min_side is not None and any(d is not None and d < rule.min_side for d in (w, h)):
        return "min_side"
    if rule.max_bytes is not None and (media.size_bytes or 0) > rule.max_bytes:
        return "max_bytes"
    return None


def _broken(platform: str, media: Iterable[Media]) -> str | None:
    """The first rule any of the media breaks."""
    return next((r for m in media if (r := broken_rule(platform, m)) is not None), None)


def route_key(platform: str, key: bytes | None, media: Iterable[Media]) -> bytes | None:
    """The key when the variant goes to the aggregator; None (export) without one or when any of
    its media breaks MEDIA_RULES."""
    rule = None if key is None else _broken(platform, media)
    if rule is not None:
        log.info("aggregator_media_export", platform=platform, rule=rule)
        return None
    return key


def hashtag_count(caption: str) -> int:
    """The hashtags in a caption, typed ones too; a "#" inside a URL is not one."""
    text = links.URL.sub(lambda m: " " + m.group()[len(links._url(m.group())) :], caption)
    return sum(run.count("#") for run in HASHTAGS.findall(text))


class AggregatorPublisher(Publisher):
    supports_idempotency = True  # the partner deduplicates idempotencyKey
    publishes_ahead = False

    def __init__(
        self, client: AggregatorClient, box: SecretBox, storage: Storage, export: ExportPublisher
    ) -> None:
        self.client, self.box, self.storage, self.export = client, box, storage, export

    def _exports(self, spec: PostSpec) -> bool:
        if spec.aggregator_profile_key is None:
            return True
        return not spec.route_fixed and _broken(spec.platform, spec.all_media) is not None

    async def validate(self, spec: PostSpec) -> list[str]:
        if self._exports(spec):
            return await self.export.validate(spec)
        name, limit = PLATFORM_NAMES[spec.platform], PLATFORM_RULES[spec.platform].limit
        text = post_text(spec.platform, spec.caption, spec.link)
        problems = []
        if len(text) > limit:
            problems.append(f"The {name} caption is over {limit} characters.")
        if spec.platform == "instagram" and (n := hashtag_count(text)) > INSTAGRAM_HASHTAGS:
            problems.append(
                f"Instagram takes at most {INSTAGRAM_HASHTAGS} hashtags, counting those typed in "
                f"the caption. This post has {n}; remove {n - INSTAGRAM_HASHTAGS}."
            )
        if spec.platform == "instagram" and spec.media is None:
            problems.append("Instagram needs an image.")
        return problems

    async def publish(self, spec: PostSpec, idempotency_key: str) -> PublishResult:
        blob = spec.aggregator_profile_key
        if not spec.route_fixed:
            blob = route_key(spec.platform, blob, spec.all_media)
        if blob is None:
            return await self.export.publish(spec, idempotency_key)
        try:
            key = read_profile_key(self.box, blob, spec.brand_id)
        except SecretUnreadable:
            # Retryable: a wrong TOKEN_ENCRYPTION_KEY is an operator fix.
            raise PublishError("profile_key_unreadable", UNREADABLE, True) from None
        try:
            media_urls = [
                await self.storage.signed_url(m.key, MEDIA_URL_SECONDS) for m in spec.all_media
            ]
        except Exception as exc:
            raise PublishError(
                "storage_unavailable", "The image storage is unavailable.", True
            ) from exc
        try:
            posted = await self.client.post(
                key,
                platform=spec.platform,
                text=spec.caption,
                media_urls=media_urls,
                first_comment=spec.first_comment,
                link=spec.link,
                idempotency_key=idempotency_key,
            )
        except AggregatorError as exc:
            message = MESSAGES[exc.code].format(name=PLATFORM_NAMES[spec.platform])
            raise PublishError(exc.code, message, exc.retryable) from None
        return PublishResult(posted.remote_id, posted.url, None)

    async def fetch_metrics(
        self,
        remote_id: str,
        *,
        brand_id: uuid.UUID,
        platform: Platform,
        aggregator_profile_key: bytes | None,
    ) -> PostMetrics | None:
        if aggregator_profile_key is None:
            return None
        try:
            key = read_profile_key(self.box, aggregator_profile_key, brand_id)
        except SecretUnreadable:
            raise PublishError("profile_key_unreadable", UNREADABLE, True) from None
        try:
            result = await self.client.post_analytics(key, platform=platform, remote_id=remote_id)
        except AggregatorError as exc:
            message = MESSAGES[exc.code].format(name=PLATFORM_NAMES[platform])
            raise PublishError(exc.code, message, exc.retryable) from None
        if all(v is None for v in result.values()):
            return None
        return PostMetrics(**result)

    async def delete(
        self,
        remote_id: str,
        *,
        brand_id: uuid.UUID,
        platform: Platform,
        aggregator_profile_key: bytes | None,
    ) -> None:
        if aggregator_profile_key is None or platform not in UNPUBLISHABLE:
            await super().delete(
                remote_id, brand_id=brand_id, platform=platform, aggregator_profile_key=None
            )
            return
        try:
            key = read_profile_key(self.box, aggregator_profile_key, brand_id)
        except SecretUnreadable:
            raise PublishError("profile_key_unreadable", UNREADABLE, True) from None
        try:
            await self.client.delete(key, platform=platform, remote_id=remote_id)
        except AggregatorError as exc:
            message = MESSAGES[exc.code].format(name=PLATFORM_NAMES[platform])
            raise PublishError(exc.code, message, exc.retryable) from None
