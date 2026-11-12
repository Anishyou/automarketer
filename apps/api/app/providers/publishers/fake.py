"""FakePublisher: records every publish in memory, no I/O (PROVIDERS=fake)."""

import asyncio
import hashlib
import uuid

from app.domain.strategy import Platform
from app.providers.publishers.base import PostMetrics, PostSpec, Publisher, PublishResult


class FakePublisher(Publisher):
    publishes_ahead = False

    def __init__(
        self,
        *,
        idempotent: bool = True,
        issues: list[str] | None = None,
        fail_before: list[BaseException] | None = None,
        fail_after: list[BaseException] | None = None,
        gate: asyncio.Event | None = None,
    ) -> None:
        self.supports_idempotency = idempotent
        self.issues = list(issues or [])
        self.fail_before = list(fail_before or [])
        self.fail_after = list(fail_after or [])  # a crash after the platform accepted the post
        self.gate = gate
        self.entered = asyncio.Event()
        self.calls: list[tuple[Platform, str]] = []
        self.published: dict[str, tuple[PostSpec, PublishResult]] = {}

    async def validate(self, spec: PostSpec) -> list[str]:
        return list(self.issues)

    async def publish(self, spec: PostSpec, idempotency_key: str) -> PublishResult:
        self.calls.append((spec.platform, idempotency_key))
        if self.gate is not None:
            self.entered.set()
            await self.gate.wait()
        if self.fail_before:
            raise self.fail_before.pop(0)
        if idempotency_key not in self.published:
            remote_id = "fake-" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:16]
            url = f"https://fake-publisher.invalid/{spec.platform}/{remote_id}"
            self.published[idempotency_key] = (spec, PublishResult(remote_id, url, None))
        if self.fail_after:
            raise self.fail_after.pop(0)
        return self.published[idempotency_key][1]

    async def fetch_metrics(
        self,
        remote_id: str,
        *,
        brand_id: uuid.UUID,
        platform: Platform,
        aggregator_profile_key: bytes | None,
    ) -> PostMetrics | None:
        return PostMetrics(100, 80, 10, 2, 1, 1, 5)
