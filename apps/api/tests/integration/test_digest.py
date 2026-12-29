"""The approval digest (FR-G6, FR-G7): the scheduler tick's digest step, the digest job and its
email, idempotent resends, template safety and the dev links command."""

import asyncio
import importlib
import json
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, time, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from tests.conftest import Committed
from tests.helpers import SeededPost, add_job, job_row, make_worker, seed_post, sql
from tests.integration.test_approval_links import (
    KEY,
    WEB,
    Member,
    Rig,
    add_member,
    open_rig,
    sign,
)
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_calendar import rows, scalar
from tests.integration.test_crawl_job import make_brand, other_workspace
from tests.integration.test_publishing import PLATFORMS, fake_publisher
from tests.unit.test_digest import run_preview

URL = re.compile(re.escape(WEB) + r"/a/([0-9a-f]{32}\.[as]\.[A-Za-z0-9_-]+)")
BLOCK = [{"level": "block", "code": "banned_word", "message": "A banned word.", "match": "x"}]


def digest_mod() -> Any:
    return importlib.import_module("app.services.approval.digest")


def pin(monkeypatch: pytest.MonkeyPatch, when: datetime) -> None:
    monkeypatch.setattr(digest_mod(), "now", lambda: when)


def tomorrow_at(hour: int, minute: int = 0) -> datetime:
    day = datetime.now(UTC).date() + timedelta(days=1)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


@pytest.fixture(autouse=True)
async def isolate(committed: Committed) -> None:
    """The tick and the worker see the whole database: only this test's brands and jobs count."""
    await sql(
        committed.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE status IN ('queued', 'running')",
    )
    await sql(committed.engine, "UPDATE brands SET digest = 'off', digest_due_at = NULL")


@pytest.fixture
async def rig(committed: Committed, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Rig]:
    async with open_rig(committed, monkeypatch) as r:
        yield r


@pytest.fixture
def storage(tmp_path: Path) -> Any:
    local = importlib.import_module("app.providers.storage.local")
    return local.LocalDiskStorage(tmp_path, signing_key=b"k" * 32)


async def tick(engine: Any) -> dict[str, int]:
    scheduler = importlib.import_module("app.workers.scheduler")
    publishers = {p: fake_publisher() for p in PLATFORMS}
    result: dict[str, int] = await asyncio.wait_for(
        scheduler.tick(engine, publishers=publishers), 10
    )
    return result


async def due_of(engine: Any, brand_id: uuid.UUID) -> datetime | None:
    found: datetime | None = await scalar(
        engine, "SELECT digest_due_at FROM brands WHERE id = :i", i=brand_id
    )
    return found


async def digest_jobs(engine: Any) -> list[dict[str, Any]]:
    return await rows(engine, "SELECT * FROM jobs WHERE type = 'digest' ORDER BY id")


async def set_brand(engine: Any, brand_id: uuid.UUID, **values: Any) -> None:
    sets = ", ".join(f"{k} = :{k}" for k in values)
    await sql(engine, f"UPDATE brands SET {sets} WHERE id = :i", i=brand_id, **values)  # noqa: S608


class TestFR_G6_Tick:
    async def test_fr_g6_14_first_tick_sets_the_due_time_and_enqueues_nothing(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pin(monkeypatch, tomorrow_at(3))
        brand = await make_brand(committed.engine, committed.workspace_id, None)
        await set_brand(committed.engine, brand, digest="daily")
        result = await tick(committed.engine)
        assert result["digests"] == 0
        assert set(result) >= {"scheduled", "reconciled", "claimed", "digests", "post_jobs"}
        assert await due_of(committed.engine, brand) == tomorrow_at(8)
        assert await digest_jobs(committed.engine) == []

    async def test_fr_g6_14_a_due_brand_gets_one_job_and_advances_a_day(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        post = await seed_post(committed.engine, committed.workspace_id, status="needs_review")
        await set_brand(committed.engine, post.brand_id, digest="daily")
        pin(monkeypatch, tomorrow_at(3))
        await tick(committed.engine)
        due = tomorrow_at(8)
        assert await due_of(committed.engine, post.brand_id) == due
        pin(monkeypatch, due + timedelta(minutes=1))
        assert (await tick(committed.engine))["digests"] == 1
        (job,) = await digest_jobs(committed.engine)
        assert job["workspace_id"] == committed.workspace_id
        assert job["max_attempts"] == 3
        assert job["payload"]["brand_ids"] == [str(post.brand_id)]
        assert datetime.fromisoformat(job["payload"]["due_at"]) == due
        assert job["dedupe_key"] == f"digest:{post.brand_id}:{job['payload']['due_at']}"
        assert await due_of(committed.engine, post.brand_id) == due + timedelta(days=1)
        # The same instant again sends nothing twice.
        assert (await tick(committed.engine))["digests"] == 0
        assert len(await digest_jobs(committed.engine)) == 1

    async def test_fr_g6_14_brands_due_together_share_a_job_per_zone_and_workspace(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        due = tomorrow_at(8)
        engine, ws = committed.engine, committed.workspace_id
        a = await seed_post(engine, ws, status="needs_review")
        b = await seed_post(engine, ws, status="needs_review")
        london = await seed_post(engine, ws, status="needs_review")
        for s in (a, b, london):
            await set_brand(engine, s.brand_id, digest="daily", digest_due_at=due)
        await set_brand(engine, london.brand_id, timezone="Europe/London")
        async with other_workspace(committed) as other_ws:
            foreign = await seed_post(engine, other_ws, status="needs_review")
            await set_brand(engine, foreign.brand_id, digest="daily", digest_due_at=due)
            pin(monkeypatch, due + timedelta(minutes=1))
            assert (await tick(engine))["digests"] == 3
            jobs = await digest_jobs(engine)
            groups = sorted((j["workspace_id"], tuple(j["payload"]["brand_ids"])) for j in jobs)
            assert groups == sorted(
                [
                    (ws, tuple(sorted([str(a.brand_id), str(b.brand_id)]))),
                    (ws, (str(london.brand_id),)),
                    (other_ws, (str(foreign.brand_id),)),
                ]
            )
            for j in jobs:
                assert j["dedupe_key"] == f"digest:{j['payload']['brand_ids'][0]}:" + str(
                    j["payload"]["due_at"]
                )

    async def test_fr_g6_14_a_due_brand_with_nothing_waiting_advances_without_a_job(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, ws = committed.engine, committed.workspace_id
        past = await seed_post(engine, ws, status="needs_review", starts_in=timedelta(days=-1))
        await seed_post(engine, ws, status="approved", brand_id=past.brand_id)
        due = tomorrow_at(8)
        await set_brand(engine, past.brand_id, digest="daily", digest_due_at=due)
        pin(monkeypatch, due + timedelta(minutes=1))
        assert (await tick(engine))["digests"] == 0
        assert await digest_jobs(engine) == []
        assert await due_of(engine, past.brand_id) == due + timedelta(days=1)

    async def test_fr_g6_14_an_off_brand_is_never_touched(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, ws = committed.engine, committed.workspace_id
        never = await seed_post(engine, ws, status="needs_review")
        stale = await seed_post(engine, ws, status="needs_review")
        due = tomorrow_at(8)
        await set_brand(engine, never.brand_id, digest="off")
        await set_brand(engine, stale.brand_id, digest="off", digest_due_at=due)
        pin(monkeypatch, due + timedelta(minutes=1))
        for _ in range(2):
            assert (await tick(engine))["digests"] == 0
        assert await due_of(engine, never.brand_id) is None
        assert await due_of(engine, stale.brand_id) == due
        assert await digest_jobs(engine) == []

    async def test_fr_g6_14_a_second_tick_skips_locked_brands(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine = committed.engine
        brand = await make_brand(engine, committed.workspace_id, None)
        await set_brand(engine, brand, digest="daily")
        pin(monkeypatch, tomorrow_at(3))
        async with engine.connect() as holder:
            await holder.execute(
                text("SELECT id FROM brands WHERE id = :i FOR UPDATE"), {"i": brand}
            )
            await tick(engine)  # returns without waiting for the lock
            assert await due_of(engine, brand) is None
            await holder.rollback()
        await tick(engine)
        assert await due_of(engine, brand) == tomorrow_at(8)


class Outbox:
    """A FakeEmailProvider that can fail once for chosen recipients; keeps every attempt."""

    def __init__(self, fail_once_for: tuple[str, ...] = ()) -> None:
        self.sent: list[Any] = []
        self.attempts: list[Any] = []
        self.fail = set(fail_once_for)

    async def send(self, email: Any) -> None:
        self.attempts.append(email)
        if email.to in self.fail:
            self.fail.discard(email.to)
            raise importlib.import_module("app.providers.email.base").EmailError("down")
        self.sent.append(email)


class Team:
    def __init__(self, owner: Member, editor: Member, viewer: Member) -> None:
        self.owner, self.editor, self.viewer = owner, editor, viewer

    @property
    def emails(self) -> list[str]:
        return [self.owner.email, self.editor.email]


async def team(c: Committed) -> Team:
    # Emails sort owner, editor, viewer: recipients are ordered by email.
    return Team(
        await add_member(c, "owner", "a-"),
        await add_member(c, "editor", "b-"),
        await add_member(c, "viewer", "c-"),
    )


def due_today() -> datetime:
    return datetime.now(UTC).replace(hour=8, minute=0, second=0, microsecond=0)


async def run_digest(
    r: Rig,
    outbox: Outbox,
    storage: Any,
    brand_ids: list[uuid.UUID],
    due_at: datetime | None = None,
    job_id: uuid.UUID | None = None,
    messenger: Any = None,
) -> dict[str, Any]:
    """Runs the digest job (the only claimable job, lesson 013) once; returns its row."""
    if job_id is None:
        payload = {
            "brand_ids": sorted(str(b) for b in brand_ids),
            "due_at": (due_at or due_today()).isoformat(),
        }
        job_id = await add_job(r.engine, r.c.workspace_id, "digest", payload, max_attempts=3)
    handler = importlib.import_module("app.workers.handlers.digest")
    worker = make_worker(
        r.engine,
        handlers={
            "digest": partial(handler.run, email=outbox, messenger=messenger, storage=storage)
        },
    )
    assert await asyncio.wait_for(worker.run_once(), 30) is True
    return await job_row(r.engine, job_id)


def tokens(body: str) -> list[str]:
    return list(dict.fromkeys(URL.findall(body)))


async def links_of(r: Rig, email: Any, member: Member, job_id: uuid.UUID) -> list[uuid.UUID]:
    """Checks the email's Approve and Skip URLs against the member's rows for the job; returns
    the shown post ids in the email's order."""
    found = tokens(email.text)
    assert set(tokens(email.html or "")) == set(found)
    by_id: dict[str, set[str]] = {}
    for token in found:
        hex_id, letter, _ = token.split(".")
        by_id.setdefault(hex_id, set()).add(letter)
    assert all(letters == {"a", "s"} for letters in by_id.values()), by_id
    stored = {
        row["id"].hex: row
        for row in await rows(
            r.engine,
            "SELECT * FROM approval_links WHERE job_id = :j AND user_id = :u",
            j=job_id,
            u=member.id,
        )
    }
    assert set(stored) == set(by_id)
    for token in found:
        hex_id, letter, _ = token.split(".")
        row = stored[hex_id]
        assert token == sign(row["id"], letter, row["post_version"], row["expires_at"])
        assert row["sent_at"] is not None
    return [stored[h]["post_id"] for h in by_id]


def until(expires_at: datetime) -> str:
    return f"{expires_at:%a} {expires_at.day} {expires_at:%b}"


async def needs_review(
    engine: Any, ws: uuid.UUID, brand_id: uuid.UUID | None, **kw: Any
) -> SeededPost:
    kw.setdefault("asset", False)
    return await seed_post(engine, ws, status="needs_review", brand_id=brand_id, **kw)


class TestFR_G6_DigestJob:
    async def test_fr_g6_15_owner_and_editor_each_get_one_email_with_working_links(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        people = await team(rig.c)
        a1 = await seed_post(engine, ws, status="needs_review", starts_in=timedelta(days=1))
        nori = a1.brand_id
        await seed(rig.c, nori, profile(name="Nori Kitchen"))
        a2 = await needs_review(engine, ws, nori, starts_in=timedelta(days=2))
        await needs_review(engine, ws, nori, starts_in=timedelta(days=-1))  # past
        await seed_post(engine, ws, status="approved", brand_id=nori)
        b1 = await seed_post(engine, ws, status="needs_review", starts_in=timedelta(days=3))
        await seed(rig.c, b1.brand_id, profile(name="Pulse Studio"))
        async with other_workspace(rig.c) as other_ws:
            foreign = await seed_post(engine, other_ws, status="needs_review")
            outbox = Outbox()
            job = await run_digest(rig, outbox, storage, [nori, b1.brand_id, foreign.brand_id])
        assert job["status"] == "succeeded", job["error"]
        assert job["result"] == {
            "outcome": "sent",
            "emails": 2,
            "messages": 0,
            "posts": 3,
            "blocked": 0,
        }
        assert [e.to for e in outbox.sent] == people.emails
        shown = [a1.post_id, a2.post_id, b1.post_id]
        for email, member in zip(outbox.sent, (people.owner, people.editor), strict=True):
            assert email.subject == "3 posts are ready for your OK"
            assert email.text and email.html
            assert await links_of(rig, email, member, job["id"]) == shown
            (expiry,) = {
                until(row["expires_at"])
                for row in await rows(
                    engine,
                    "SELECT expires_at FROM approval_links WHERE job_id = :j AND user_id = :u",
                    j=job["id"],
                    u=member.id,
                )
            }
            body = email.text
            assert "Hi," in body
            assert "Approve and a post goes out exactly as you see it here." in body
            assert "Skip and it won't go out." in body
            assert any(
                f"You get this email because you approve posts for {names}. "
                "It comes every day at 08:00." in body
                for names in ("Nori Kitchen and Pulse Studio", "Pulse Studio and Nori Kitchen")
            ), body
            assert f"Each Approve and Skip link works once, until {expiry}." in body
            assert "Manage notifications" in body
            assert f"{WEB}/settings/notifications" in body
            assert "Review them all in AutoMarketer" in body
            assert f"{WEB}/review" in body
            assert f"Sent by AutoMarketer to {member.email}" in body
            assert "Showing the first 10" not in body
            assert "need a fix" not in body
            assert "One tap approves each one." in email.html
            for part in (email.text, email.html):
                assert "Unsubscribe" not in part
        foreign_links = await scalar(
            engine,
            "SELECT count(*) FROM approval_links WHERE post_id = :p",
            p=foreign.post_id,
        )
        assert foreign_links == 0
        # An emailed link works on the landing page.
        approve = tokens(outbox.sent[1].text)[0]
        r = await rig.tap(approve)
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "approved"

    async def test_fr_g6_15_twelve_posts_show_the_first_ten(self, rig: Rig, storage: Any) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        people = await team(rig.c)
        first = await needs_review(engine, ws, None, starts_in=timedelta(days=1))
        brand = first.brand_id
        posts = [first] + [
            await needs_review(engine, ws, brand, starts_in=timedelta(days=1, hours=i))
            for i in range(1, 12)
        ]
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [brand])
        assert job["result"] == {
            "outcome": "sent",
            "emails": 2,
            "messages": 0,
            "posts": 12,
            "blocked": 0,
        }
        for email, member in zip(outbox.sent, (people.owner, people.editor), strict=True):
            assert email.subject == "12 posts are ready for your OK"
            shown = await links_of(rig, email, member, job["id"])
            assert shown == [p.post_id for p in posts[:10]]
            assert "Showing the first 10. The rest are waiting in AutoMarketer." in email.text

    async def test_fr_g6_15_blocked_posts_are_counted_without_links(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        people = await team(rig.c)
        ok = await needs_review(engine, ws, None, starts_in=timedelta(days=1))
        brand = ok.brand_id
        await set_brand(engine, brand, digest="weekly")
        blocked = [await needs_review(engine, ws, brand, flags=BLOCK) for _ in range(2)]
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [brand])
        assert job["result"] == {
            "outcome": "sent",
            "emails": 2,
            "messages": 0,
            "posts": 1,
            "blocked": 2,
        }
        for email, member in zip(outbox.sent, (people.owner, people.editor), strict=True):
            assert email.subject == "1 post is ready for your OK"
            assert await links_of(rig, email, member, job["id"]) == [ok.post_id]
            assert "2 more need a fix before they can go out." in email.text
            assert f"{WEB}/review" in email.text
            assert "It comes every Monday at 08:00." in email.text
        for b in blocked:
            n = await scalar(
                engine, "SELECT count(*) FROM approval_links WHERE post_id = :p", p=b.post_id
            )
            assert n == 0

    async def test_fr_g6_15_only_blocked_posts_still_send_without_links(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        people = await team(rig.c)
        blocked = await needs_review(engine, ws, None, flags=BLOCK)
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [blocked.brand_id])
        assert job["result"] == {
            "outcome": "sent",
            "emails": 2,
            "messages": 0,
            "posts": 0,
            "blocked": 1,
        }
        assert [e.to for e in outbox.sent] == people.emails
        for email in outbox.sent:
            assert email.subject == "1 post needs a fix before it can go out"
            assert "One tap approves" not in (email.html or "")
            assert URL.findall(email.text) == []
            assert URL.findall(email.html or "") == []
            assert f"{WEB}/review" in email.text
        assert (
            await rows(engine, "SELECT id FROM approval_links WHERE job_id = :j", j=job["id"]) == []
        )

    async def test_fr_g6_15_nothing_waiting_sends_nothing(self, rig: Rig, storage: Any) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        await team(rig.c)
        past = await needs_review(engine, ws, None, starts_in=timedelta(days=-1))
        await seed_post(engine, ws, status="approved", brand_id=past.brand_id)
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [past.brand_id])
        assert job["status"] == "succeeded", job["error"]
        assert job["result"] == {"outcome": "skipped"}
        assert outbox.attempts == []

    async def test_fr_l4_someone_without_approval_emails_gets_no_digest(
        self, rig: Rig, storage: Any
    ) -> None:
        people = await team(rig.c)
        post = await needs_review(rig.engine, rig.c.workspace_id, None)
        outbox = Outbox()
        await sql(
            rig.engine,
            "UPDATE memberships SET approval_emails = false WHERE user_id = :u",
            u=people.owner.id,
        )
        job = await run_digest(rig, outbox, storage, [post.brand_id])
        assert job["result"]["emails"] == 1
        assert [e.to for e in outbox.sent] == people.emails[1:]

    async def test_fr_g6_15_an_off_brand_is_left_out(self, rig: Rig, storage: Any) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        await team(rig.c)
        post = await needs_review(engine, ws, None)
        await set_brand(engine, post.brand_id, digest="off")
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [post.brand_id])
        assert job["result"] == {"outcome": "skipped"}
        assert outbox.attempts == []


class TestFR_G6_Idempotency:
    async def test_fr_g6_16_a_retry_resends_only_to_the_failed_recipient_with_the_same_links(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        people = await team(rig.c)
        a = await needs_review(engine, ws, None, starts_in=timedelta(days=1))
        b = await needs_review(engine, ws, a.brand_id, starts_in=timedelta(days=2))
        outbox = Outbox(fail_once_for=(people.editor.email,))
        job = await run_digest(rig, outbox, storage, [a.brand_id])
        assert job["status"] == "queued", job
        assert [e.to for e in outbox.sent] == [people.owner.email]
        (failed,) = [e for e in outbox.attempts if e.to == people.editor.email]
        assert failed.subject == "2 posts are ready for your OK"

        # A post is approved in between; the resend keeps the counts it rendered.
        await sql(engine, "UPDATE posts SET status = 'approved' WHERE id = :i", i=b.post_id)
        await sql(
            engine,
            "UPDATE jobs SET run_after = now() - interval '1 second' WHERE id = :i",
            i=job["id"],
        )
        job = await run_digest(rig, outbox, storage, [], job_id=job["id"])
        assert job["status"] == "succeeded", job["error"]
        assert [e.to for e in outbox.sent] == people.emails
        resent = outbox.sent[1]
        assert resent.subject == failed.subject
        assert tokens(resent.text) == tokens(failed.text)
        assert await links_of(rig, resent, people.editor, job["id"]) == [a.post_id, b.post_id]
        assert len([e for e in outbox.attempts if e.to == people.owner.email]) == 1


class TestFR_G6_Round2:
    """Regressions from review round 1."""

    async def test_fr_g6_16_one_unreachable_recipient_does_not_stop_the_others(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        people = await team(rig.c)
        post = await needs_review(engine, ws, None, starts_in=timedelta(days=1))
        # The owner sorts first and can't be reached: the editor still gets the email.
        outbox = Outbox(fail_once_for=(people.owner.email,))
        job = await run_digest(rig, outbox, storage, [post.brand_id])
        assert job["status"] == "queued", job
        assert [e.to for e in outbox.sent] == [people.editor.email]
        await sql(
            engine,
            "UPDATE jobs SET run_after = now() - interval '1 second' WHERE id = :i",
            i=job["id"],
        )
        job = await run_digest(rig, outbox, storage, [], job_id=job["id"])
        assert job["status"] == "succeeded", job["error"]
        assert sorted(e.to for e in outbox.sent) == sorted(people.emails)

    async def test_fr_g6_16_a_brand_switched_off_before_the_retry_still_renders(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        people = await team(rig.c)
        a = await needs_review(engine, ws, None, starts_in=timedelta(days=1))
        b = await needs_review(engine, ws, None, starts_in=timedelta(days=2))
        await seed(rig.c, b.brand_id, profile(name="Pulse Studio"))
        outbox = Outbox(fail_once_for=(people.editor.email,))
        job = await run_digest(rig, outbox, storage, [a.brand_id, b.brand_id])
        assert job["status"] == "queued", job
        await set_brand(engine, b.brand_id, digest="off")
        await sql(
            engine,
            "UPDATE jobs SET run_after = now() - interval '1 second' WHERE id = :i",
            i=job["id"],
        )
        job = await run_digest(rig, outbox, storage, [], job_id=job["id"])
        assert job["status"] == "succeeded", job["error"]
        resent = outbox.sent[-1]
        assert resent.to == people.editor.email
        assert "Pulse Studio" in resent.text
        assert await links_of(rig, resent, people.editor, job["id"]) == [a.post_id, b.post_id]

    async def test_fr_g6_19_weekly_footer_names_the_day_quiet_hours_move_it_to(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        await team(rig.c)
        post = await needs_review(engine, ws, None, starts_in=timedelta(days=3))
        await set_brand(
            engine, post.brand_id, digest="weekly", quiet_start=time(7, 0), quiet_end=time(2, 0)
        )
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [post.brand_id])
        assert job["status"] == "succeeded", job["error"]
        assert "It comes every Tuesday at 02:00." in outbox.sent[0].text

    async def test_fr_g6_19_the_image_alt_is_the_variants_alt_text(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        await team(rig.c)
        post = await seed_post(engine, ws, status="needs_review")  # the asset's alt_text is ""
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [post.brand_id])
        assert job["status"] == "succeeded", job["error"]
        assert 'alt="A bowl of tonkotsu ramen"' in (outbox.sent[0].html or "")

    async def test_fr_g6_18_link_rows_are_written_in_post_id_order(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        people = await team(rig.c)
        later = await needs_review(engine, ws, None, starts_in=timedelta(days=3))
        sooner = await needs_review(engine, ws, later.brand_id, starts_in=timedelta(days=1))
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [later.brand_id])
        written = await rows(
            engine,
            "SELECT post_id FROM approval_links WHERE job_id = :j AND user_id = :u ORDER BY id",
            j=job["id"],
            u=people.owner.id,
        )
        # Inserted in the order approve_many locks posts (id); the email keeps the time order.
        assert [r["post_id"] for r in written] == sorted([later.post_id, sooner.post_id])
        assert await links_of(rig, outbox.sent[0], people.owner, job["id"]) == [
            sooner.post_id,
            later.post_id,
        ]


class TestFR_G6_Template:
    async def test_fr_g6_18_brand_name_and_caption_are_escaped(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        await team(rig.c)
        post = await needs_review(engine, ws, None)
        await seed(rig.c, post.brand_id, profile(name='Nori <script>alert("x")</script>'))
        await sql(
            engine,
            "UPDATE post_variants SET text = :t WHERE post_id = :i",
            t='Ramen <b onclick="steal()">tonight</b>',
            i=post.post_id,
        )
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [post.brand_id])
        assert job["status"] == "succeeded", job["error"]
        html = outbox.sent[0].html
        assert html is not None
        lowered = html.lower()
        assert "<script" not in lowered
        assert "<link" not in lowered
        assert 'rel="stylesheet"' not in lowered
        assert "&lt;script&gt;" in html
        assert 'alert("x")' not in html
        assert "<b onclick" not in html
        assert "&lt;b onclick=" in html


class TestFR_G7_DevLinks:
    async def test_fr_g6_18_dev_links_print_two_urls_for_that_post_and_member(
        self, rig: Rig, migrated_database_url: str
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        member = await add_member(rig.c, "editor")
        post = await needs_review(engine, ws, None)
        env = {
            "PROVIDERS": "fake",
            "DATABASE_URL": migrated_database_url,
            "APPROVAL_LINK_KEY": KEY,
            "PUBLIC_WEB_URL": WEB,
        }
        args = ("--links", str(post.post_id), "--user", member.email)
        out = await asyncio.to_thread(run_preview, *args, **env)
        assert out.returncode == 0, out.stderr
        found = tokens(out.stdout)
        assert sorted(t.split(".")[1] for t in found) == ["a", "s"]
        (hex_id,) = {t.split(".")[0] for t in found}
        (row,) = await rows(
            engine, "SELECT * FROM approval_links WHERE id = :i", i=uuid.UUID(hex=hex_id)
        )
        assert (row["post_id"], row["user_id"]) == (post.post_id, member.id)
        for token in found:
            letter = token.split(".")[1]
            assert token == sign(row["id"], letter, row["post_version"], row["expires_at"])
        # A second run reuses the row.
        again = await asyncio.to_thread(run_preview, *args, **env)
        assert again.returncode == 0, again.stderr
        assert {t.split(".")[0] for t in tokens(again.stdout)} == {hex_id}
        r = await rig.tap(next(t for t in found if ".a." in t))
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "approved"


class TestFR_E2_VideoCards:
    async def test_fr_e2_23_a_rendered_video_is_a_note_in_the_email_and_no_url_on_the_landing(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        await team(rig.c)
        video = await seed_post(engine, ws, status="needs_review", starts_in=timedelta(days=1))
        image = await seed_post(engine, ws, status="needs_review", starts_in=timedelta(days=2))
        scenes = [str(uuid.uuid4()) for _ in range(5)]
        await sql(
            engine, "UPDATE assets SET deleted_at = now() WHERE parent_id = :i", i=video.asset_id
        )
        await sql(
            engine,
            "UPDATE assets SET type = 'video', ext = 'mp4', width = 1080, height = 1920,"
            " provider = 'video_render', model = 'slideshow', prompt_used = :p WHERE id = :i",
            p=json.dumps(scenes),
            i=video.asset_id,
        )
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [video.brand_id, image.brand_id])
        assert job["status"] == "succeeded", job["error"]
        email = outbox.sent[0]
        note = "Slideshow video of 5 photos"
        assert email.html is not None
        assert email.html.count(note) == 1
        assert email.text.count(note) == 1
        assert email.html.count("<img") == 1  # the image post keeps its picture, the video has none
        # The approval landing page gives no URL for the video and keeps the image post's.
        member = await rig.member()
        r = await rig.tap((await rig.link(video, member)).approve)
        assert r.status_code == 200, r.text
        assert r.json()["post"]["photo_url"] is None
        r = await rig.tap((await rig.link(image, member)).approve)
        assert r.status_code == 200, r.text
        assert isinstance(r.json()["post"]["photo_url"], str)
