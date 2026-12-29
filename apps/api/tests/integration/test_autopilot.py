"""Autopilot's silent approval (FR-G4): announced by email, approved a day later unless someone
decided first, and off by default."""

import json
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, cast

import pytest

from app.services.approval import autopilot
from app.workers.handlers import autopilot_notice
from tests.helpers import make_worker, sql
from tests.integration.test_calendar import Env, rows
from tests.integration.test_digest import Outbox
from tests.integration.test_review import (
    approve,
    call,
    edit,
    env,
    events,
    flag,
    ig,
    make_post,
    post_row,
    ready,
    rig,
    undo,
    user_of,
    with_photo,
)

__all__ = ["env", "rig"]


async def on(env: Env) -> None:
    await ready(env)
    await env.save_strategy(autopilot=True)


async def add_editor(env: Env) -> str:
    """A second approver; their email address."""
    editor = await user_of(env, await env.c.sign_in("editor"))
    (user,) = await rows(env.c.engine, "SELECT email FROM users WHERE id = :i", i=editor)
    email: str = user["email"]
    return email


async def notice(env: Env, outbox: Outbox | None = None) -> tuple[dict[str, Any], Outbox]:
    """Runs the waiting notice job; its row and the emails."""
    outbox = outbox or Outbox()
    await sql(env.c.engine, "UPDATE jobs SET run_after = now() WHERE type = 'autopilot_notice'")
    await sql(env.c.engine, "UPDATE jobs SET status = 'succeeded' WHERE type <> 'autopilot_notice'")
    run: Any = partial(autopilot_notice.run, email=cast(Any, outbox))
    assert await make_worker(env.c.engine, handlers={"autopilot_notice": run}).run_once()
    return (await jobs(env))[-1], outbox


async def jobs(env: Env) -> list[dict[str, Any]]:
    return await rows(
        env.c.engine, "SELECT * FROM jobs WHERE type = 'autopilot_notice' ORDER BY id"
    )


def later(monkeypatch: pytest.MonkeyPatch, by: timedelta) -> None:
    at = datetime.now(UTC) + by
    monkeypatch.setattr(autopilot, "now", lambda: at)


DAY = timedelta(hours=24, minutes=32)


class TestFR_G4:
    async def test_fr_g4_a_post_is_announced_and_approved_a_day_later(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await on(env)
        post = await with_photo(env, rig)
        assert await autopilot.run(env.c.engine) == 0
        assert await autopilot.run(env.c.engine) == 0
        (job,) = await jobs(env)  # one, also after another tick
        assert (await post_row(env, post))["auto_approve_at"] is None  # nobody was told yet
        job, outbox = await notice(env)
        assert job["result"] == {"outcome": "sent", "posts": 1, "emails": len(outbox.sent)}
        (email,) = outbox.sent
        assert email.subject == "1 post will be approved tomorrow"
        until = (await post_row(env, post))["auto_approve_at"]
        assert until - datetime.now(UTC) > timedelta(hours=24)
        for part in (email.text, email.html):
            assert f"{until:%H:%M}" in part
            assert "/review" in part
        shown = await call(env, "GET", f"/v1/posts/{post}")
        assert datetime.fromisoformat(shown.json()["auto_approve_at"]) == until

        later(monkeypatch, timedelta(hours=24, minutes=20))
        assert await autopilot.run(env.c.engine) == 0
        later(monkeypatch, DAY)
        assert await autopilot.run(env.c.engine) == 1
        row = await post_row(env, post)
        assert (row["status"], row["version"], row["auto_approve_at"]) == ("approved", 2, None)
        (event,) = await events(env, post)
        assert (event["kind"], event["channel"], event["actor_id"]) == ("approve", "auto", None)

    async def test_fr_g4_off_by_default_and_turning_it_on_is_audited(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        await autopilot.run(env.c.engine)
        assert await jobs(env) == []
        await env.save_strategy(autopilot=True)
        await env.save_strategy(autopilot=True)  # no change, no event
        await autopilot.run(env.c.engine)
        await notice(env)
        await env.save_strategy(autopilot=False)
        found = await rows(
            env.c.engine,
            "SELECT action, actor_id, details FROM audit_events"
            " WHERE action LIKE 'autopilot%' ORDER BY id",
        )
        assert [e["action"] for e in found] == ["autopilot.turned_on", "autopilot.turned_off"]
        assert found[0]["actor_id"] == await user_of(env)
        assert found[0]["details"] == {"brand_id": str(env.brand_id)}
        # On again: the post is announced again, not approved on the old promise.
        await env.save_strategy(autopilot=True)
        later(monkeypatch, DAY)
        assert await autopilot.run(env.c.engine) == 0
        assert (await post_row(env, post))["status"] == "needs_review"

    @pytest.mark.parametrize("level", ["warn", "block"])
    async def test_fr_g4_a_post_with_a_flag_waits_for_a_person(
        self, level: str, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await on(env)
        await with_photo(env, rig, flags=[flag("competitor_name", level)])
        await make_post(env, days=0)  # goes out too soon
        await autopilot.run(env.c.engine)
        assert await jobs(env) == []

        clean = await with_photo(env, rig, days=4)
        await autopilot.run(env.c.engine)
        await notice(env)
        await sql(
            env.c.engine,
            "UPDATE post_variants SET review_flags = CAST(:f AS jsonb) WHERE post_id = :i",
            f=json.dumps([flag("competitor_name", level)]),
            i=clean,
        )
        later(monkeypatch, DAY)
        assert await autopilot.run(env.c.engine) == 0
        row = await post_row(env, clean)
        assert (row["status"], row["auto_approve_at"]) == ("needs_review", None)

    async def test_fr_g4_a_persons_step_starts_over_or_ends_it(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await on(env)
        edited, taken_back = await with_photo(env, rig), await with_photo(env, rig, days=4)
        await autopilot.run(env.c.engine)
        await notice(env)
        assert (await edit(env, edited, ig(text="Other words."))).is_success
        assert (await approve(env, taken_back)).is_success
        assert (await undo(env, taken_back)).is_success
        for post in (edited, taken_back):
            assert (await post_row(env, post))["auto_approve_at"] is None
        later(monkeypatch, DAY)
        assert await autopilot.run(env.c.engine) == 0
        # The edit is announced once its check is done; what someone took back is theirs.
        await sql(env.c.engine, "UPDATE post_variants SET review_flags = '[]'")
        await sql(env.c.engine, "UPDATE posts SET pending_job_id = NULL")
        monkeypatch.setattr(autopilot, "now", lambda: datetime.now(UTC) + timedelta(hours=1))
        await autopilot.run(env.c.engine)
        await notice(env)
        assert (await post_row(env, edited))["auto_approve_at"] is not None
        assert (await post_row(env, taken_back))["auto_approve_at"] is None

    async def test_fr_g4_nothing_is_approved_when_the_email_never_left(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await on(env)
        post = await with_photo(env, rig)
        await autopilot.run(env.c.engine)
        users = await rows(env.c.engine, "SELECT email FROM users")
        job, outbox = await notice(env, Outbox(tuple(u["email"] for u in users)))
        assert (job["status"], outbox.sent) == ("queued", [])
        assert (await post_row(env, post))["auto_approve_at"] is None
        later(monkeypatch, DAY)
        assert await autopilot.run(env.c.engine) == 0

    async def test_fr_g4_nothing_is_approved_when_there_is_nobody_to_tell(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await on(env)
        post = await with_photo(env, rig)
        await sql(
            env.c.engine,
            "UPDATE memberships SET approval_emails = false, role = 'editor'"
            " WHERE workspace_id = :w",
            w=env.c.workspace_id,
        )
        await autopilot.run(env.c.engine)
        job, outbox = await notice(env)
        assert (job["status"], outbox.attempts) == ("queued", [])
        assert (await post_row(env, post))["auto_approve_at"] is None
        later(monkeypatch, DAY)
        assert await autopilot.run(env.c.engine) == 0

    async def test_fr_g4_an_approver_whose_email_failed_is_told_before_the_time_is_set(
        self, env: Env, rig: Any
    ) -> None:
        await on(env)
        editor = await add_editor(env)
        post = await with_photo(env, rig)
        await autopilot.run(env.c.engine)
        job, outbox = await notice(env, Outbox((editor,)))
        (first,) = outbox.sent
        assert first.to != editor and job["status"] == "queued"
        assert (await post_row(env, post))["auto_approve_at"] is None

        job, outbox = await notice(env)
        (second,) = outbox.sent  # the other one isn't told twice
        assert (second.to, second.subject) == (editor, first.subject)
        until = (await post_row(env, post))["auto_approve_at"]
        assert f"{until:%H:%M}" in first.text and f"{until:%H:%M}" in second.text
        assert job["result"] == {"outcome": "sent", "posts": 1, "emails": 2}

    async def test_fr_g4_an_address_that_never_works_does_not_stop_autopilot(
        self, env: Env, rig: Any
    ) -> None:
        await on(env)
        editor = await add_editor(env)
        post = await with_photo(env, rig)
        await autopilot.run(env.c.engine)
        await notice(env, Outbox((editor,)))
        await sql(env.c.engine, "UPDATE jobs SET max_attempts = 2")
        job, _ = await notice(env, Outbox((editor,)))
        assert job["status"] == "succeeded"
        assert (await post_row(env, post))["auto_approve_at"] is not None

    async def test_fr_g4_a_late_retry_announces_afresh_and_leaves_changed_posts_out(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await on(env)
        editor = await add_editor(env)
        post, edited = await with_photo(env, rig), await with_photo(env, rig, days=4)
        await autopilot.run(env.c.engine)
        _, outbox = await notice(env, Outbox((editor,)))
        assert outbox.sent[0].subject == "2 posts will be approved tomorrow"
        assert (await edit(env, edited, ig(text="Other words."))).is_success
        later(monkeypatch, timedelta(hours=2))
        job, outbox = await notice(env)
        assert job["result"] == {"outcome": "sent", "posts": 1, "emails": 2}
        assert len(outbox.sent) == 2  # everyone gets the new time
        until = (await post_row(env, post))["auto_approve_at"]
        assert until - datetime.now(UTC) > timedelta(hours=26)
        assert (await post_row(env, edited))["auto_approve_at"] is None

    async def test_fr_g4_a_post_whose_photo_is_gone_is_not_announced(
        self, env: Env, rig: Any
    ) -> None:
        await on(env)
        await with_photo(env, rig)
        await sql(env.c.engine, "UPDATE assets SET deleted_at = now()")
        await autopilot.run(env.c.engine)
        assert await jobs(env) == []

    async def test_fr_g4_undo_takes_autopilots_approval_back(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await on(env)
        post = await with_photo(env, rig)
        await autopilot.run(env.c.engine)
        await notice(env)
        later(monkeypatch, DAY)
        assert await autopilot.run(env.c.engine) == 1
        r = await undo(env, post)
        assert r.is_success, r.text
        assert (await post_row(env, post))["status"] == "needs_review"
        assert await autopilot.run(env.c.engine) == 0

    async def test_fr_l5_a_workspace_being_deleted_approves_nothing(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await on(env)
        post = await with_photo(env, rig)
        await autopilot.run(env.c.engine)
        await notice(env)
        other = await with_photo(env, rig, days=4)
        await sql(
            env.c.engine,
            "UPDATE workspaces SET delete_after = now() + interval '7 days' WHERE id = :w",
            w=env.c.workspace_id,
        )
        later(monkeypatch, DAY)
        assert await autopilot.run(env.c.engine) == 0
        assert len(await jobs(env)) == 1  # nothing new is announced either
        for p in (post, other):
            assert (await post_row(env, p))["status"] == "needs_review"
