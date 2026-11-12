"""POST /v1/posts/{post_id}/publish-now (job 036; FR-H6, FR-H3, NFR-R2)."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import Committed
from tests.helpers import as_, client_for, make_app, seed_post, sql
from tests.integration.test_crawl_job import other_workspace
from tests.integration.test_publishing import (
    Rig,
    attempts_of,
    counts,
    mod,
    one,
    post_row,
    publish_jobs,
)

IMAGE_DELETED = "The image for Instagram was deleted."
NOT_PUBLISHABLE = (
    "approved",
    "publishing",
    "published",
    "exported",
    "needs_review",
    "draft",
    "generating",
    "rejected",
)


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


class Env:
    def __init__(self, c: Committed, client: httpx.AsyncClient, storage: Any) -> None:
        self.c, self.client, self.storage = c, client, storage
        self.rig = Rig(c, storage)

    async def call(
        self,
        post_id: Any,
        *,
        role: str = "editor",
        body: dict[str, Any] | None = None,
        send_body: bool = True,
    ) -> httpx.Response:
        token = await self.c.sign_in(role)
        kwargs: dict[str, Any] = {"json": body if body is not None else {}} if send_body else {}
        return await self.client.post(
            f"/v1/posts/{post_id}/publish-now", headers=as_(token), **kwargs
        )

    async def post(self, post_id: uuid.UUID) -> dict[str, Any]:
        return await post_row(self.c.engine, post_id)

    async def now(self) -> datetime:
        row = await one(self.c.engine, "SELECT now() AS t")
        assert row is not None
        t: datetime = row["t"]
        return t

    async def seed(self, **kwargs: Any) -> Any:
        return await self.rig.seed(**kwargs)

    async def failed(self, **kwargs: Any) -> Any:
        s = await self.seed(status="failed", **kwargs)
        await sql(
            self.c.engine,
            "UPDATE posts SET failure_reason = 'Boom.', publish_round = 1, "
            "publish_at = now() - interval '1 hour' WHERE id = :i",
            i=s.post_id,
        )
        return s

    async def attempt(
        self,
        s: Any,
        platform: str,
        status: str,
        *,
        attempt_no: int = 1,
        round_: int = 1,
    ) -> None:
        models = mod("app.domain.publishing")
        variant = s.variants[platform]
        async with AsyncSession(self.c.engine, expire_on_commit=False) as db:
            db.add(
                models.PublishAttempt(
                    workspace_id=self.c.workspace_id,
                    post_id=s.post_id,
                    post_variant_id=variant,
                    platform=platform,
                    attempt_no=attempt_no,
                    round=round_,
                    idempotency_key=f"{variant}:{attempt_no}",
                    status=status,
                    remote_id=f"remote-{platform}" if status == "succeeded" else None,
                    url=f"https://{platform}.example/p/1" if status == "succeeded" else None,
                    error_code="boom" if status == "failed" else None,
                    error_message="Boom." if status == "failed" else None,
                    finished_at=datetime.now(UTC),
                )
            )
            await db.commit()


@pytest.fixture
async def env(committed: Committed, tmp_path: Path) -> AsyncIterator[Env]:
    app = make_app(storage_local_root=tmp_path / "store", storage_signing_key="s" * 32)

    async def db() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[mod("app.db.session").get_db] = db
    storage = mod("app.providers.storage.local").LocalDiskStorage(
        tmp_path / "files", signing_key=b"k" * 32
    )
    app.dependency_overrides[mod("app.api.assets").get_storage] = lambda: storage
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        yield Env(committed, client, storage)


def error(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


class TestFR_H6_publish_now:
    async def test_fr_h6_1_failed_post_is_scheduled_and_claimed_by_one_tick(self, env: Env) -> None:
        s = await env.failed()
        await env.attempt(s, "instagram", "failed")
        attempts = await attempts_of(env.c.engine, s.post_id)
        r = await env.call(s.post_id)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "scheduled"
        post = await env.post(s.post_id)
        assert post["status"] == "scheduled"
        assert post["publish_round"] == 2
        assert post["publish_recoveries"] == 0
        assert post["failure_reason"] is None
        assert post["publish_job_id"] is None
        assert post["publish_at"] <= await env.now()
        assert await attempts_of(env.c.engine, s.post_id) == attempts
        assert await env.rig.tick() == counts(claimed=1)
        assert (await env.post(s.post_id))["status"] == "publishing"

    async def test_fr_h6_2_scheduled_post_goes_now_and_a_repeat_changes_nothing(
        self, env: Env
    ) -> None:
        s = await env.seed()
        assert await env.rig.tick() == counts(scheduled=1)
        before = await env.post(s.post_id)
        assert before["publish_at"] > await env.now()
        r = await env.call(s.post_id)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "scheduled"
        once = await env.post(s.post_id)
        assert once["publish_at"] <= await env.now()
        assert r.json()["publish_at"] is not None
        assert once["publish_round"] == before["publish_round"] + 1
        again = await env.call(s.post_id)
        assert again.status_code == 200, again.text
        assert await env.post(s.post_id) == once
        assert await publish_jobs(env.c.engine, env.c.workspace_id) == []

    @pytest.mark.parametrize("status", NOT_PUBLISHABLE)
    async def test_fr_h6_3_other_statuses_answer_409(self, env: Env, status: str) -> None:
        s = await env.seed(status=status)
        before = await env.post(s.post_id)
        r = await env.call(s.post_id)
        assert error(r) == (409, "post_not_publishable")
        assert r.json()["error"]["details"] == {"status": status}
        assert await env.post(s.post_id) == before

    async def test_fr_h6_3_a_failed_post_without_variants_has_nothing_to_publish(
        self, env: Env
    ) -> None:
        s = await env.failed()
        await sql(env.c.engine, "DELETE FROM post_variants WHERE post_id = :i", i=s.post_id)
        before = await env.post(s.post_id)
        r = await env.call(s.post_id)
        assert error(r) == (409, "nothing_to_publish")
        assert r.json()["error"]["message"] == "The post has nothing to publish."
        assert await env.post(s.post_id) == before

    async def test_fr_h6_4_viewer_and_foreign_and_malformed_ids(self, env: Env) -> None:
        s = await env.failed()
        before = await env.post(s.post_id)
        r = await env.call(s.post_id, role="viewer")
        assert error(r) == (403, "forbidden")
        assert await env.post(s.post_id) == before
        async with other_workspace(env.c) as ws:
            foreign = await seed_post(env.c.engine, ws, status="failed", asset=False)
            foreign_before = await post_row(env.c.engine, foreign.post_id)
            for ident in (foreign.post_id, uuid.uuid4(), "not-a-uuid"):
                r = await env.call(ident)
                assert error(r) == (404, "post_not_found"), ident
            assert await post_row(env.c.engine, foreign.post_id) == foreign_before

    async def test_fr_h6_8_undo_after_publish_now_before_the_tick(self, env: Env) -> None:
        s = await env.seed(status="needs_review")
        token = await env.c.sign_in("editor")
        r = await env.client.post(
            f"/v1/posts/{s.post_id}/approve", json={"base_version": 1}, headers=as_(token)
        )
        assert r.status_code == 200, r.text
        assert await env.rig.tick() == counts(scheduled=1)
        r = await env.call(s.post_id)
        assert r.status_code == 200, r.text
        assert (await env.post(s.post_id))["status"] == "scheduled"
        r = await env.client.post(f"/v1/posts/{s.post_id}/undo", headers=as_(token))
        assert r.status_code == 200, r.text
        assert (await env.post(s.post_id))["status"] == "needs_review"
        assert await env.rig.tick() == counts()
        assert await publish_jobs(env.c.engine, env.c.workspace_id) == []

    async def test_fr_h6_8_publish_now_after_undo_answers_409(self, env: Env) -> None:
        s = await env.seed(status="needs_review")
        token = await env.c.sign_in("editor")
        r = await env.client.post(
            f"/v1/posts/{s.post_id}/approve", json={"base_version": 1}, headers=as_(token)
        )
        assert r.status_code == 200, r.text
        assert await env.rig.tick() == counts(scheduled=1)
        r = await env.client.post(f"/v1/posts/{s.post_id}/undo", headers=as_(token))
        assert r.status_code == 200, r.text
        r = await env.call(s.post_id)
        assert error(r) == (409, "post_not_publishable")
        assert (await env.post(s.post_id))["status"] == "needs_review"

    async def test_fr_h6_9_a_deleted_image_fails_again_and_sends_nothing(self, env: Env) -> None:
        s = await env.failed(asset_deleted=True)
        r = await env.call(s.post_id)
        assert r.status_code == 200, r.text
        assert await env.rig.tick() == counts(claimed=1)
        await env.rig.run_once()
        post = await env.post(s.post_id)
        assert post["status"] == "failed"
        assert post["failure_reason"] == IMAGE_DELETED
        assert env.rig.fake.calls == []


class TestNFR_R2_publish_now:
    async def test_nfr_r2_5_partial_publish_stays_publishing_and_sends_only_the_failed_one(
        self, env: Env
    ) -> None:
        s = await env.failed(platforms=("instagram", "facebook"))
        await env.attempt(s, "instagram", "succeeded")
        await env.attempt(s, "facebook", "failed")
        r = await env.call(s.post_id)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "publishing"
        post = await env.post(s.post_id)
        assert post["status"] == "publishing"
        assert post["publish_round"] == 2
        job_id = post["publish_job_id"]
        assert job_id is not None
        [job] = await publish_jobs(env.c.engine, env.c.workspace_id)
        assert (job["id"], job["status"]) == (job_id, "queued")
        await env.rig.run_once()
        new = (await attempts_of(env.c.engine, s.post_id))[2:]
        assert [(a["platform"], a["round"], a["attempt_no"]) for a in new] == [("facebook", 2, 2)]
        assert env.rig.fake.calls == [("facebook", f"{s.variants['facebook']}:2")]
        assert (await env.post(s.post_id))["status"] == "published"

    async def test_nfr_r2_6_unknown_outcome_needs_confirmation(self, env: Env) -> None:
        s = await env.failed(platforms=("instagram", "facebook"))
        await env.attempt(s, "instagram", "succeeded")
        await env.attempt(s, "facebook", "unknown")
        attempts = await attempts_of(env.c.engine, s.post_id)
        before = await env.post(s.post_id)
        r = await env.call(s.post_id, send_body=False)
        assert error(r) == (409, "outcome_unknown")
        assert r.json()["error"]["details"] == {"platforms": ["facebook"]}
        assert r.json()["error"]["message"] == (
            "We can't tell whether this post went out. Check the platform first."
        )
        assert await attempts_of(env.c.engine, s.post_id) == attempts
        assert await publish_jobs(env.c.engine, env.c.workspace_id) == []
        assert (await env.post(s.post_id))["publish_round"] == before["publish_round"]
        r = await env.call(s.post_id, body={"confirm_unknown": True, "x": 1})
        assert r.status_code == 422, r.text
        assert await env.post(s.post_id) == before
        r = await env.call(s.post_id, body={"confirm_unknown": True})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "publishing"
        assert len(await publish_jobs(env.c.engine, env.c.workspace_id)) == 1

    @pytest.mark.parametrize("partial", [False, True])
    async def test_nfr_r2_7_two_concurrent_calls_make_one_round(
        self, env: Env, partial: bool
    ) -> None:
        s = await env.failed(platforms=("instagram", "facebook") if partial else ("instagram",))
        if partial:
            await env.attempt(s, "instagram", "succeeded")
            await env.attempt(s, "facebook", "failed")
        first, second = await asyncio.gather(env.call(s.post_id), env.call(s.post_id))
        codes = sorted([first.status_code, second.status_code])
        assert 200 in codes and codes[1] in (200, 409), (first.text, second.text)
        for r in (first, second):
            if r.status_code == 409:
                assert error(r) == (409, "post_not_publishable")
        assert (await env.post(s.post_id))["publish_round"] == 2
        assert len(await publish_jobs(env.c.engine, env.c.workspace_id)) <= 1

    async def test_nfr_r2_7_a_call_whose_transaction_began_first_sees_the_round_as_due(
        self, env: Env
    ) -> None:
        """Round 2: the waiter's now() predates the winner's publish_at; only the wall clock
        tells it the post is already due."""
        s = await env.failed()
        publish_now = mod("app.services.publish_now").publish_now
        async with AsyncSession(env.c.engine, expire_on_commit=False) as late:
            await late.execute(sql_text("SELECT now()"))  # its transaction (and now()) start here
            await asyncio.sleep(0.05)
            r = await env.call(s.post_id)
            assert r.status_code == 200, r.text
            once = await env.post(s.post_id)
            assert once["publish_round"] == 2
            await publish_now(late, env.c.workspace_id, s.post_id, False)
        assert await env.post(s.post_id) == once

    async def test_nfr_r2_7_a_call_waits_on_the_row_lock_of_one_in_flight(self, env: Env) -> None:
        """Round 2: a second call while the first holds the row reads the first one's result,
        so it changes nothing (without the lock it would write its own publish_at over it)."""
        s = await env.failed()
        publish_now = mod("app.services.publish_now").publish_now
        async with (
            AsyncSession(env.c.engine) as first,
            AsyncSession(env.c.engine, expire_on_commit=False) as second,
        ):
            await first.execute(
                sql_text("SELECT id FROM posts WHERE id = :i FOR UPDATE"), {"i": s.post_id}
            )
            waiting = asyncio.create_task(publish_now(second, env.c.workspace_id, s.post_id, False))
            await asyncio.sleep(0.2)
            assert not waiting.done()
            await first.execute(
                sql_text(
                    "UPDATE posts SET status = 'scheduled', publish_round = 2, "
                    "failure_reason = NULL, publish_recoveries = 0, publish_job_id = NULL, "
                    "publish_at = now() WHERE id = :i"
                ),
                {"i": s.post_id},
            )
            await first.commit()
            once = await env.post(s.post_id)
            await asyncio.wait_for(waiting, 5)
        assert await env.post(s.post_id) == once
