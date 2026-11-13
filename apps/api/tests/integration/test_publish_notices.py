"""Publish-failed and export-ready emails (FR-H4): the `publish_notice` jobs the publisher and the
reconcile step enqueue in their own transaction, the quiet-hours hold, the email itself and the
worker that sends it. The build's modules are imported at call time."""

import html
import importlib
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from app.providers.email.base import EmailError
from app.providers.email.fake import FakeEmailProvider
from app.providers.publishers.base import PostSpec, PublishResult
from app.providers.publishers.fake import FakePublisher
from tests.conftest import Committed
from tests.helpers import (
    SeededPost,
    default_handlers,
    job_row,
    make_worker,
    queue_cls,
    seed_post,
    sql,
)
from tests.integration.test_approval_links import Member, add_member
from tests.integration.test_crawl_job import other_workspace
from tests.integration.test_publishing import (
    IN_DOUBT_IG,
    PAST,
    PLATFORMS,
    Rig,
    claimed,
    counts,
    export_publisher,
    make_due,
    mod,
    one,
    post_row,
    publish_error,
    requeue_now,
)

PERMANENT = ("account_suspended", "The account is suspended.", False)
SUBJECTS = {
    "failed": "A post couldn't be published",
    "exported": "A post is ready to post by hand",
}


def notices() -> Any:
    return importlib.import_module("app.services.approval.notices")


def notice_email() -> Any:
    return importlib.import_module("app.services.approval.notice_email")


def digest() -> Any:
    return importlib.import_module("app.services.approval.digest")


def permanent() -> Exception:
    return publish_error(*PERMANENT)


@dataclass
class Team:
    owner: Member
    admin: Member
    editor: Member
    viewer: Member

    @property
    def recipients(self) -> list[Member]:
        return [self.owner, self.admin, self.editor]


@pytest.fixture(autouse=True)
async def isolate(committed: Committed) -> None:
    """The tick and the worker see the whole database: park everything left by other tests."""
    await sql(
        committed.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE status IN ('queued', 'running')",
    )
    await sql(
        committed.engine,
        "UPDATE posts SET status = 'rejected' "
        "WHERE status IN ('approved', 'scheduled', 'publishing')",
    )


@pytest.fixture
def storage(tmp_path: Path) -> Any:
    return mod("app.providers.storage.local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)


@pytest.fixture
def rig(committed: Committed, storage: Any) -> Rig:
    return Rig(committed, storage)


@pytest.fixture
async def team(committed: Committed) -> AsyncIterator[Team]:
    """An owner, an admin, an editor and a viewer here, and an editor in another workspace."""
    members = Team(
        owner=await add_member(committed, "owner"),
        admin=await add_member(committed, "admin"),
        editor=await add_member(committed, "editor"),
        viewer=await add_member(committed, "viewer"),
    )
    async with other_workspace(committed) as ws:
        await add_member(Committed(committed.engine, ws), "editor")
        yield members


async def notice_jobs(engine: Any, post_id: uuid.UUID) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT * FROM jobs WHERE type = 'publish_notice' "
                "AND payload->>'post_id' = :p ORDER BY dedupe_key"
            ),
            {"p": str(post_id)},
        )
        return [dict(r._mapping) for r in result]


def check_jobs(
    jobs: list[dict[str, Any]],
    post_id: uuid.UUID,
    round_: int,
    kind: str,
    recipients: list[Member],
    status: str = "queued",
) -> None:
    """Exactly one job per recipient for this round, with the spec's key, payload and attempts."""
    mine = [j for j in jobs if j["payload"]["round"] == round_]
    want = {m.id: f"publish_notice:{post_id}:{round_}:{m.id}" for m in recipients}
    assert sorted(j["dedupe_key"] for j in mine) == sorted(want.values())
    for j in mine:
        user = uuid.UUID(j["payload"]["user_id"])
        assert user in want
        assert j["dedupe_key"] == want[user]
        assert j["payload"] == {
            "post_id": str(post_id),
            "user_id": str(user),
            "round": round_,
            "kind": kind,
        }
        assert j["max_attempts"] == 8
        assert j["status"] == status


async def failed_with(
    r: Rig, t: Team, s: SeededPost, reason: str | None = None
) -> list[dict[str, Any]]:
    post = await post_row(r.engine, s.post_id)
    assert post["status"] == "failed"
    assert post["failure_reason"]
    if reason is not None:
        assert post["failure_reason"] == reason
    jobs = await notice_jobs(r.engine, s.post_id)
    check_jobs(jobs, s.post_id, post["publish_round"], "failed", t.recipients)
    return jobs


class TestFR_H4_NoticeEnqueue:
    # AC 1: the five failed sites of _publish
    async def test_fr_h4_1_no_variants(self, rig: Rig, team: Team) -> None:
        s, _ = await claimed(rig)
        await sql(rig.engine, "DELETE FROM post_variants WHERE post_id = :i", i=s.post_id)
        await rig.run_once()
        await failed_with(rig, team, s, "The post has nothing to publish.")

    async def test_fr_h4_1_a_refused_in_doubt_resend(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        r = Rig(committed, storage, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()  # accepted, then the worker crashed: in doubt
        assert await notice_jobs(r.engine, s.post_id) == []
        await sql(r.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=s.asset_id)
        await requeue_now(r.engine, job_id)
        await r.run_once()
        await failed_with(r, team, s, "The image for Instagram was deleted.")

    async def test_fr_h4_1_validation_failed_on_a_new_attempt(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        r = Rig(committed, storage, issues=["a", "b"])
        s, _ = await claimed(r)
        await r.run_once()
        await failed_with(r, team, s, "a; b")

    async def test_fr_h4_1_an_in_doubt_resend_failing_after_max_recoveries(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        r = Rig(committed, storage, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()
        r.fake.fail_before.append(publish_error("refused", "Refused.", True))
        await sql(r.engine, "UPDATE posts SET publish_recoveries = 3 WHERE id = :i", i=s.post_id)
        await requeue_now(r.engine, job_id)
        await r.run_once()
        await failed_with(r, team, s, IN_DOUBT_IG)

    async def test_fr_h4_1_a_permanent_publish_error(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        r = Rig(committed, storage, fail_before=[permanent()])
        s, _ = await claimed(r)
        await r.run_once()
        await failed_with(r, team, s, PERMANENT[1])

    async def test_fr_h4_1_a_retryable_error_past_the_retry_delays(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        err = publish_error("rate_limited", "Slow down.", True)
        r = Rig(committed, storage, fail_before=[err] * 4)
        s, _ = await claimed(r, platforms=("gbp",))
        for _ in range(3):
            await r.run_once()
            assert await notice_jobs(r.engine, s.post_id) == []  # retries notify nobody
            await make_due(r.engine, s.post_id)
            assert (await r.tick())["claimed"] == 1
        await r.run_once()
        await failed_with(r, team, s, "Google Business Profile kept failing: Slow down.")

    # AC 2: exported and published
    async def test_fr_h4_2_an_export_notifies_the_editors(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        r = Rig(committed, storage).route(**{p: export_publisher(storage) for p in PLATFORMS})
        s, _ = await claimed(r)
        await r.run_once()
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "exported"
        jobs = await notice_jobs(r.engine, s.post_id)
        check_jobs(jobs, s.post_id, post["publish_round"], "exported", team.recipients)

    async def test_fr_h4_2_a_mixed_post_that_ends_exported_notifies_the_editors(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        r = Rig(committed, storage).route(facebook=export_publisher(storage))
        s, _ = await claimed(r, platforms=("instagram", "facebook"))
        await r.run_once()
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "exported"
        jobs = await notice_jobs(r.engine, s.post_id)
        check_jobs(jobs, s.post_id, post["publish_round"], "exported", team.recipients)

    async def test_fr_h4_2_a_published_post_sends_nothing(self, rig: Rig, team: Team) -> None:
        notices()  # the feature must exist, or an empty result proves nothing
        s, _ = await claimed(rig, platforms=("instagram", "facebook"))
        await rig.run_once()
        assert (await post_row(rig.engine, s.post_id))["status"] == "published"
        assert await notice_jobs(rig.engine, s.post_id) == []

    # AC 3: reconcile
    async def test_fr_h4_3_a_cancelled_job(self, rig: Rig, team: Team) -> None:
        s, job_id = await claimed(rig)
        await sql(rig.engine, "UPDATE jobs SET status = 'cancelled' WHERE id = :i", i=job_id)
        assert await rig.tick() == counts(reconciled=1)
        await failed_with(rig, team, s, "Publishing was cancelled.")

    async def test_fr_h4_3_recoveries_used_up(self, rig: Rig, team: Team) -> None:
        s, job_id = await claimed(rig)
        await sql(rig.engine, "UPDATE jobs SET status = 'succeeded' WHERE id = :i", i=job_id)
        await sql(rig.engine, "UPDATE posts SET publish_recoveries = 3 WHERE id = :i", i=s.post_id)
        assert await rig.tick() == counts(reconciled=1)
        await failed_with(rig, team, s, "Publishing stopped and could not be resumed.")

    async def test_fr_h4_3_an_attempt_in_doubt(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        r = Rig(committed, storage, fail_before=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()  # the attempt is left publishing
        await sql(r.engine, "UPDATE jobs SET status = 'dead' WHERE id = :i", i=job_id)
        await sql(r.engine, "UPDATE posts SET publish_recoveries = 3 WHERE id = :i", i=s.post_id)
        assert await r.tick() == counts(reconciled=1)
        await failed_with(r, team, s, IN_DOUBT_IG)

    # AC 4: nothing without a terminal write
    async def test_fr_h4_4_a_run_that_lost_the_post_enqueues_nothing(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        notices()  # the feature must exist, or an empty result proves nothing

        class Hijacked(FakePublisher):
            post_id: uuid.UUID | None = None

            async def publish(self, spec: PostSpec, idempotency_key: str) -> PublishResult:
                await sql(
                    committed.engine,
                    "UPDATE posts SET publish_job_id = NULL WHERE id = :i",
                    i=self.post_id,
                )
                return await super().publish(spec, idempotency_key)

        hijacked = Hijacked(fail_before=[permanent()])
        r = Rig(committed, storage).route(**{p: hijacked for p in PLATFORMS})
        s, job_id = await claimed(r)
        hijacked.post_id = s.post_id
        await r.run_once()
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "skipped"
        assert (await post_row(r.engine, s.post_id))["status"] == "publishing"
        assert await notice_jobs(r.engine, s.post_id) == []

    async def test_fr_h4_4_a_reconcile_write_that_matched_nothing_enqueues_nothing(
        self, rig: Rig, team: Team, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        notices()  # the feature must exist, or an empty result proves nothing
        scheduler = importlib.import_module("app.workers.scheduler")
        real = scheduler.settle_in_doubt

        async def moved(s: AsyncSession, post_id: uuid.UUID) -> str | None:
            # The post is `scheduled` again by the time the failed write runs.
            await s.execute(
                text("UPDATE posts SET status = 'scheduled', publish_job_id = NULL WHERE id = :i"),
                {"i": post_id},
            )
            reason: str | None = await real(s, post_id)
            return reason

        monkeypatch.setattr(scheduler, "settle_in_doubt", moved)
        s, job_id = await claimed(rig)
        await sql(rig.engine, "UPDATE jobs SET status = 'cancelled' WHERE id = :i", i=job_id)
        assert (await rig.tick())["reconciled"] == 0
        assert (await post_row(rig.engine, s.post_id))["status"] != "failed"
        assert await notice_jobs(rig.engine, s.post_id) == []

    async def test_fr_h4_4_enqueue_twice_leaves_one_job_per_member(
        self, committed: Committed, team: Team
    ) -> None:
        s = await seed_post(committed.engine, committed.workspace_id, status="failed", asset=False)
        for _ in range(2):
            async with AsyncSession(committed.engine) as db, db.begin():
                assert await notices().enqueue(db, s.post_id, "failed") == 3
        jobs = await notice_jobs(committed.engine, s.post_id)
        check_jobs(jobs, s.post_id, 0, "failed", team.recipients)

    # AC 5: once per round
    async def test_fr_h4_5_a_new_round_notifies_again_and_the_old_round_does_not_repeat(
        self, committed: Committed, storage: Any, team: Team
    ) -> None:
        r = Rig(committed, storage, fail_before=[permanent(), permanent()])
        s, _ = await claimed(r)
        await r.run_once()
        first = await failed_with(r, team, s)
        assert {j["payload"]["round"] for j in first} == {1}
        async with AsyncSession(committed.engine, expire_on_commit=False) as db:
            await mod("app.services.publish_now").publish_now(
                db, committed.workspace_id, s.post_id, False
            )
            await db.commit()
        assert await r.tick() == counts(claimed=1)
        await r.run_once()  # parks round 1's jobs first
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["publish_round"]) == ("failed", 2)
        jobs = await notice_jobs(r.engine, s.post_id)
        check_jobs(jobs, s.post_id, 1, "failed", team.recipients, status="succeeded")
        check_jobs(jobs, s.post_id, 2, "failed", team.recipients)
        assert len(jobs) == 6

    # AC 6: no recipients, and a failing enqueue
    async def test_fr_h4_6_a_workspace_without_members(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_before=[permanent()])
        s, _ = await claimed(r)
        await r.run_once()
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", PERMANENT[1])
        async with AsyncSession(committed.engine) as db, db.begin():
            assert await notices().enqueue(db, s.post_id, "failed") == 0
        assert await notice_jobs(r.engine, s.post_id) == []

    async def test_fr_h4_6_a_workspace_with_only_a_viewer(
        self, committed: Committed, storage: Any
    ) -> None:
        await add_member(committed, "viewer")
        r = Rig(committed, storage, fail_before=[permanent()])
        s, _ = await claimed(r)
        await r.run_once()
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", PERMANENT[1])
        async with AsyncSession(committed.engine) as db, db.begin():
            assert await notices().enqueue(db, s.post_id, "failed") == 0
        assert await notice_jobs(r.engine, s.post_id) == []

    @staticmethod
    def break_notice_enqueue(monkeypatch: pytest.MonkeyPatch) -> None:
        queue = queue_cls()
        real = queue.enqueue

        async def enqueue(db: AsyncSession, **kwargs: Any) -> Any:
            if kwargs.get("type") == "publish_notice":
                raise RuntimeError("queue is down")
            return await real(db, **kwargs)

        monkeypatch.setattr(queue, "enqueue", staticmethod(enqueue))

    async def test_fr_h4_6_a_failing_enqueue_still_commits_failed(
        self, committed: Committed, storage: Any, team: Team, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.break_notice_enqueue(monkeypatch)
        r = Rig(committed, storage, fail_before=[permanent()])
        s, _ = await claimed(r)
        with capture_logs() as logs:
            await r.run_once()
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", PERMANENT[1])
        assert await notice_jobs(r.engine, s.post_id) == []
        warned = [e for e in logs if e["event"] == "publish_notice_enqueue_failed"]
        assert len(warned) == 1
        assert str(warned[0]["post_id"]) == str(s.post_id)
        assert warned[0]["kind"] == "failed"

    async def test_fr_h4_6_a_failing_enqueue_does_not_stop_the_reconcile_batch(
        self, rig: Rig, team: Team, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.break_notice_enqueue(monkeypatch)
        first = await rig.seed(starts_in=PAST)
        second = await rig.seed(starts_in=PAST)
        assert await rig.tick() == counts(scheduled=2, claimed=2)
        await sql(
            rig.engine,
            "UPDATE jobs SET status = 'cancelled' WHERE id IN "
            "(SELECT publish_job_id FROM posts WHERE id IN (:a, :b))",
            a=first.post_id,
            b=second.post_id,
        )
        with capture_logs() as logs:
            assert await rig.tick() == counts(reconciled=2)
        for s in (first, second):
            post = await post_row(rig.engine, s.post_id)
            assert (post["status"], post["failure_reason"]) == (
                "failed",
                "Publishing was cancelled.",
            )
            assert await notice_jobs(rig.engine, s.post_id) == []
        warned = {str(e["post_id"]) for e in logs if e["event"] == "publish_notice_enqueue_failed"}
        assert warned == {str(first.post_id), str(second.post_id)}

    # AC 12: the quiet-hours hold, computed once at enqueue
    LONDON_NIGHT = (time(22, 0), time(7, 0))

    async def quiet_brand(self, r: Rig, s: SeededPost) -> None:
        await sql(
            r.engine,
            "UPDATE brands SET timezone = 'Europe/London', quiet_start = :a, quiet_end = :b "
            "WHERE id = :i",
            a=self.LONDON_NIGHT[0],
            b=self.LONDON_NIGHT[1],
            i=s.brand_id,
        )

    async def due_now(self, r: Rig, post_id: uuid.UUID) -> bool:
        row = await one(
            r.engine,
            "SELECT bool_and(run_after <= clock_timestamp()) AS due FROM jobs "
            "WHERE type = 'publish_notice' AND payload->>'post_id' = :p",
            p=str(post_id),
        )
        assert row is not None
        return bool(row["due"])

    async def test_fr_h4_12_a_failed_notice_inside_the_quiet_window_is_held(
        self, committed: Committed, storage: Any, team: Team, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pinned = datetime(2030, 1, 15, 23, 30, tzinfo=UTC)  # London is on GMT: 23:30 local
        monkeypatch.setattr(notices(), "now", lambda: pinned)
        r = Rig(committed, storage, fail_before=[permanent()])
        s, _ = await claimed(r)
        await self.quiet_brand(r, s)
        await r.run_once()
        release = notices().release_at(pinned, "Europe/London", self.LONDON_NIGHT)
        assert release == datetime(2030, 1, 16, 7, 0, tzinfo=UTC)
        jobs = await failed_with(r, team, s)
        assert {j["run_after"] for j in jobs} == {release}
        assert not await self.due_now(r, s.post_id)

    async def test_fr_h4_12_an_exported_notice_is_never_held(
        self, committed: Committed, storage: Any, team: Team, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pinned = datetime(2030, 1, 15, 23, 30, tzinfo=UTC)
        monkeypatch.setattr(notices(), "now", lambda: pinned)
        r = Rig(committed, storage).route(**{p: export_publisher(storage) for p in PLATFORMS})
        s, _ = await claimed(r)
        await self.quiet_brand(r, s)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"
        jobs = await notice_jobs(r.engine, s.post_id)
        check_jobs(jobs, s.post_id, 1, "exported", team.recipients)
        assert await self.due_now(r, s.post_id)

    async def test_fr_h4_12_a_brand_without_quiet_hours_is_not_held(
        self, committed: Committed, storage: Any, team: Team, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(notices(), "now", lambda: datetime(2030, 1, 15, 23, 30, tzinfo=UTC))
        r = Rig(committed, storage, fail_before=[permanent()])
        s, _ = await claimed(r)
        await r.run_once()
        await failed_with(r, team, s)
        assert await self.due_now(r, s.post_id)


# ---- the email ------------------------------------------------------------------------------

AUCKLAND_START = datetime(2030, 6, 10, 20, 30, tzinfo=UTC)  # 08:30 on the 11th in Auckland
REASON = "The account is suspended."


async def post_for_email(
    c: Committed,
    *,
    status: str = "failed",
    reason: str | None = REASON,
    tz: str = "Pacific/Auckland",
    **seed: Any,
) -> SeededPost:
    seed.setdefault("asset", False)
    s = await seed_post(c.engine, c.workspace_id, status=status, **seed)
    await sql(c.engine, "UPDATE brands SET timezone = :z WHERE id = :i", z=tz, i=s.brand_id)
    await sql(
        c.engine,
        "UPDATE calendar_slots SET starts_at = :t WHERE id = :i",
        t=AUCKLAND_START,
        i=s.slot_id,
    )
    await sql(
        c.engine,
        "UPDATE posts SET failure_reason = :r, publish_round = 1 WHERE id = :i",
        r=reason,
        i=s.post_id,
    )
    s.starts_at = AUCKLAND_START
    return s


async def add_attempt(c: Committed, s: SeededPost, platform: str, status: str) -> None:
    models = mod("app.domain.publishing")
    variant = s.variants[platform]
    async with AsyncSession(c.engine, expire_on_commit=False) as db:
        db.add(
            models.PublishAttempt(
                workspace_id=c.workspace_id,
                post_id=s.post_id,
                post_variant_id=variant,
                platform=platform,
                attempt_no=1,
                round=1,
                idempotency_key=f"{variant}:1",
                status=status,
                remote_id=f"remote-{platform}" if status == "succeeded" else None,
                url=f"https://{platform}.example/p/1" if status == "succeeded" else None,
                error_code="boom" if status == "failed" else None,
                error_message="Boom." if status == "failed" else None,
                finished_at=datetime.now(UTC),
            )
        )
        await db.commit()


def ctx_for(c: Committed) -> Any:
    return SimpleNamespace(
        workspace_id=c.workspace_id,
        job_id=uuid.uuid4(),
        attempt=1,
        queue=SimpleNamespace(engine=c.engine),
    )


async def send(
    c: Committed,
    outbox: FakeEmailProvider,
    member: Member,
    s: SeededPost,
    *,
    kind: str = "failed",
    round_: int = 1,
    user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = await notice_email().send(
        c.engine,
        outbox,
        ctx=ctx_for(c),
        post_id=s.post_id,
        user_id=user_id or member.id,
        round=round_,
        kind=kind,
    )
    return result


def post_url(post_id: uuid.UUID) -> str:
    base = importlib.import_module("app.core.settings").get_settings().public_web_url
    return f"{base}/posts/{post_id}"


class TestFR_H4_NoticeEmail:
    # AC 7
    async def test_fr_h4_7_a_failed_notice_for_an_auckland_brand_without_a_profile(
        self, committed: Committed, team: Team
    ) -> None:
        s = await post_for_email(committed)
        outbox = FakeEmailProvider()
        result = await send(committed, outbox, team.editor, s)
        assert result == {"outcome": "sent", "kind": "failed"}
        [email] = outbox.sent
        assert email.to == team.editor.email
        assert email.subject == SUBJECTS["failed"]
        zone = importlib.import_module("app.services.strategy.calendar").zone
        when = digest()._when(AUCKLAND_START.astimezone(zone("Pacific/Auckland")))
        url = post_url(s.post_id)
        assert email.text == (
            "AutoMarketer\n\nHi,\n\nA post couldn't be published\n\n"
            f"Your brand's post for {when} hit a problem.\n\n"
            f"Why: {REASON}\n\n"
            f"Open the post to see what happened: {url}\n\n"
            "--\nYou get this email because you approve posts for Your brand.\n"
            f"Sent by AutoMarketer to {team.editor.email}\n"
        )
        assert digest()._when(AUCKLAND_START) not in email.text
        assert email.html is not None
        body = html.unescape(email.html)
        assert f'href="{url}"' in email.html
        assert f"Your brand's post for {when} hit a problem." in body
        assert "You get this email because you approve posts for Your brand." in body
        assert f"Sent by AutoMarketer to {team.editor.email}" in body

    # AC 8
    async def test_fr_h4_8_an_in_doubt_post_says_a_problem_and_never_try_again(
        self, committed: Committed, team: Team
    ) -> None:
        s = await post_for_email(committed, reason=IN_DOUBT_IG)
        await add_attempt(committed, s, "instagram", "unknown")
        outbox = FakeEmailProvider()
        assert (await send(committed, outbox, team.owner, s))["outcome"] == "sent"
        self.assert_neutral(outbox.sent[0], s)
        assert IN_DOUBT_IG in outbox.sent[0].text

    async def test_fr_h4_8_a_partly_live_post_says_a_problem_and_never_didnt_go_out(
        self, committed: Committed, team: Team
    ) -> None:
        s = await post_for_email(
            committed, reason="Suspended.", platforms=("instagram", "facebook")
        )
        await add_attempt(committed, s, "instagram", "succeeded")
        await add_attempt(committed, s, "facebook", "failed")
        outbox = FakeEmailProvider()
        assert (await send(committed, outbox, team.owner, s))["outcome"] == "sent"
        self.assert_neutral(outbox.sent[0], s)

    @staticmethod
    def assert_neutral(email: Any, s: SeededPost) -> None:
        for body in (email.text, html.unescape(email.html)):
            assert "hit a problem." in body
            assert "Open the post to see what happened" in body
            assert "didn't go out" not in body
            assert "try again" not in body.lower()
        assert f"Open the post to see what happened: {post_url(s.post_id)}" in email.text

    async def test_fr_h4_8_an_exported_notice(self, committed: Committed, team: Team) -> None:
        s = await post_for_email(committed, status="exported", reason=None)
        outbox = FakeEmailProvider()
        result = await send(committed, outbox, team.admin, s, kind="exported")
        assert result == {"outcome": "sent", "kind": "exported"}
        [email] = outbox.sent
        assert email.subject == SUBJECTS["exported"]
        assert "has an export ready: its media and caption, to post by hand." in email.text
        assert f"Download it from the post: {post_url(s.post_id)}" in email.text
        assert "Why:" not in email.text

    # AC 9: one test per skip branch
    async def skipped(self, c: Committed, outbox: FakeEmailProvider, *args: Any, **kw: Any) -> None:
        assert await send(c, outbox, *args, **kw) == {"outcome": "skipped"}
        assert outbox.sent == []

    async def test_fr_h4_9_the_post_was_deleted(self, committed: Committed, team: Team) -> None:
        s = await post_for_email(committed)
        await sql(committed.engine, "DELETE FROM posts WHERE id = :i", i=s.post_id)
        await self.skipped(committed, FakeEmailProvider(), team.editor, s)

    async def test_fr_h4_9_the_status_is_no_longer_the_kind(
        self, committed: Committed, team: Team
    ) -> None:
        s = await post_for_email(committed)
        await sql(
            committed.engine, "UPDATE posts SET status = 'needs_review' WHERE id = :i", i=s.post_id
        )
        await self.skipped(committed, FakeEmailProvider(), team.editor, s)

    async def test_fr_h4_9_the_round_moved_on(self, committed: Committed, team: Team) -> None:
        s = await post_for_email(committed)
        await self.skipped(committed, FakeEmailProvider(), team.editor, s, round_=2)

    async def test_fr_h4_9_the_user_was_removed(self, committed: Committed, team: Team) -> None:
        s = await post_for_email(committed)
        await sql(committed.engine, "DELETE FROM memberships WHERE user_id = :u", u=team.editor.id)
        await self.skipped(committed, FakeEmailProvider(), team.editor, s)

    async def test_fr_h4_9_the_user_was_demoted_to_viewer(
        self, committed: Committed, team: Team
    ) -> None:
        s = await post_for_email(committed)
        await sql(
            committed.engine,
            "UPDATE memberships SET role = 'viewer' WHERE user_id = :u",
            u=team.editor.id,
        )
        await self.skipped(committed, FakeEmailProvider(), team.editor, s)

    # AC 14
    async def test_fr_h4_14_logs_hold_the_ids_but_not_the_address(
        self, committed: Committed, team: Team
    ) -> None:
        s = await post_for_email(committed)
        outbox = FakeEmailProvider()
        with capture_logs() as logs:
            await send(committed, outbox, team.editor, s)
            await send(committed, outbox, team.editor, s, round_=2)
        sent = [e for e in logs if e["event"] == "publish_notice_sent"]
        skipped = [e for e in logs if e["event"] == "publish_notice_skipped"]
        assert len(sent) == 1
        assert len(skipped) == 1
        for entry in sent + skipped:
            assert str(entry["post_id"]) == str(s.post_id)
            assert str(entry["user_id"]) == str(team.editor.id)
            assert entry["kind"] == "failed"
        assert team.editor.email not in repr(logs)
        assert SUBJECTS["failed"] not in repr(logs)
        assert REASON not in repr(logs)


# ---- the worker -----------------------------------------------------------------------------


class Outbox:
    """An email provider that fails for chosen recipients or everyone, and keeps what it sent."""

    def __init__(self, fail_for: tuple[str, ...] = (), always: bool = False) -> None:
        self.sent: list[Any] = []
        self.fail_for = set(fail_for)
        self.always = always

    async def send(self, email: Any) -> None:
        if self.always or email.to in self.fail_for:
            raise EmailError("down")
        self.sent.append(email)


class TestFR_H4_NoticeWorker:
    async def setup_notices(self, c: Committed, *members: Member) -> tuple[SeededPost, list[Any]]:
        s = await post_for_email(c)
        async with AsyncSession(c.engine, expire_on_commit=False) as db:
            assert await notices().enqueue(db, s.post_id, "failed") == len(members)
            await db.commit()
        jobs = await notice_jobs(c.engine, s.post_id)
        return s, jobs

    def worker(self, c: Committed, outbox: Any) -> Any:
        handlers = default_handlers()
        handler = importlib.import_module("app.workers.handlers.publish_notice")
        handlers["publish_notice"] = partial(handler.run, email=outbox)
        return make_worker(c.engine, handlers=handlers)

    async def test_fr_h4_13_publish_notice_is_a_registered_handler(self) -> None:
        handlers = importlib.import_module("app.workers.handlers").HANDLERS
        assert "publish_notice" in handlers

    async def test_fr_h4_13_a_failing_provider_retries_only_that_recipient(
        self, committed: Committed
    ) -> None:
        a = await add_member(committed, "editor")
        b = await add_member(committed, "admin")
        s, jobs = await self.setup_notices(committed, a, b)
        outbox = Outbox(fail_for=(a.email,))
        worker = self.worker(committed, outbox)
        assert await worker.run_once() is True
        assert await worker.run_once() is True
        by_user = {j["payload"]["user_id"]: j["id"] for j in jobs}
        failing = await job_row(committed.engine, by_user[str(a.id)])
        sending = await job_row(committed.engine, by_user[str(b.id)])
        assert (failing["status"], failing["attempts"]) == ("queued", 1)
        clock = await one(committed.engine, "SELECT now() AS t")
        assert clock is not None
        assert timedelta(seconds=5) < failing["run_after"] - clock["t"] <= timedelta(seconds=11)
        assert sending["status"] == "succeeded"
        assert [e.to for e in outbox.sent] == [b.email]
        # The provider recovers and the retry is due: exactly one more email, then done.
        outbox.fail_for.clear()
        await requeue_now(committed.engine, failing["id"])
        assert await worker.run_once() is True
        assert (await job_row(committed.engine, failing["id"]))["status"] == "succeeded"
        assert sorted(e.to for e in outbox.sent) == sorted([a.email, b.email])
        assert await worker.run_once() is False
        assert len(outbox.sent) == 2

    async def test_fr_h4_13_a_provider_that_always_fails_ends_the_job_dead_after_8_attempts(
        self, committed: Committed
    ) -> None:
        a = await add_member(committed, "editor")
        s, [job] = await self.setup_notices(committed, a)
        outbox = Outbox(always=True)
        worker = self.worker(committed, outbox)
        for _ in range(8):
            assert await worker.run_once() is True
            row = await job_row(committed.engine, job["id"])
            if row["status"] == "queued":
                await requeue_now(committed.engine, job["id"])
        row = await job_row(committed.engine, job["id"])
        assert (row["status"], row["attempts"]) == ("dead", 8)
        assert outbox.sent == []
        assert await worker.run_once() is False
