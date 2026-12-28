"""The Publisher interface (FR-H2): one platform variant at a time, deduplicated by an
idempotency key where the platform allows it (NFR-R2)."""

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from app.domain.strategy import PLATFORM_NAMES, Platform


@dataclass(frozen=True)
class Media:
    key: str  # a storage key
    content_type: str
    ext: str
    width: int | None = None
    height: int | None = None
    size_bytes: int | None = None


@dataclass(frozen=True)
class PostSpec:
    """What a publisher sends; no attempt data, so it can be validated before any attempt."""

    workspace_id: uuid.UUID
    brand_id: uuid.UUID
    post_id: uuid.UUID
    post_variant_id: uuid.UUID
    platform: Platform
    caption: str
    first_comment: str | None
    link: str | None
    alt_text: str
    ai_generated: bool
    scheduled_for: datetime  # the slot's UTC starts_at
    media: Media | None
    # A carousel's images after `media`, in order (FR-E2).
    slides: tuple[Media, ...] = ()
    # The brand's SecretBox-encrypted profile key when the platform is connected (FR-H8).
    aggregator_profile_key: bytes | None = field(default=None, repr=False)
    # True when the caller already chose the route (the key, or None for export) before the
    # write-ahead, so the publisher never derives it again (an in-doubt re-send keeps it).
    route_fixed: bool = False

    @property
    def all_media(self) -> tuple[Media, ...]:
        """The cover, then the slides."""
        return () if self.media is None else (self.media, *self.slides)


@dataclass(frozen=True)
class PublishResult:
    remote_id: str | None
    url: str | None
    export_key: str | None  # set when the post was exported for manual posting


@dataclass(frozen=True)
class PostMetrics:
    """None: the platform gave no value for that metric."""

    impressions: int | None
    reach: int | None
    likes: int | None
    comments: int | None
    shares: int | None
    saves: int | None
    clicks: int | None


class PublishError(Exception):
    """The platform refused the post. `message` is the publisher's own text, never a raw platform
    response, a token or the caption."""

    def __init__(self, code: str, message: str, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.message = message
        self.retryable = retryable


class Publisher(ABC):
    supports_idempotency: bool  # publish() with a key it has seen returns the first result
    publishes_ahead: bool  # runs as soon as the post is scheduled, not at the slot time

    @abstractmethod
    async def validate(self, spec: PostSpec) -> list[str]:
        """Why the platform would refuse the post; empty when it would accept it."""

    @abstractmethod
    async def publish(self, spec: PostSpec, idempotency_key: str) -> PublishResult:
        """Raises PublishError when the platform refuses the post."""

    @abstractmethod
    async def fetch_metrics(
        self,
        remote_id: str,
        *,
        brand_id: uuid.UUID,
        platform: Platform,
        aggregator_profile_key: bytes | None,
    ) -> PostMetrics | None:
        """None when there are no metrics (never a PostMetrics of seven Nones); raises
        PublishError on failure."""

    async def delete(
        self,
        remote_id: str,
        *,
        brand_id: uuid.UUID,
        platform: Platform,
        aggregator_profile_key: bytes | None,
    ) -> None:
        """Removes a live post (FR-H6); raises PublishError, `unpublish_unsupported` unless the
        publisher can."""
        name = PLATFORM_NAMES[platform]
        raise PublishError(
            "unpublish_unsupported",
            f"We can't remove posts from {name}. Delete it in the {name} app.",
            False,
        )
