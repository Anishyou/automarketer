"""Client review links (FR-G5): signed, expiring, approve and comment only."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.services import client_links
from app.services.approval import autopilot
from tests.helpers import as_, sql
from tests.integration.test_calendar import Env, rows
from tests.integration.test_crawl_job import make_brand
from tests.integration.test_review import (
    call,
    code,
    edit,
    env,
    events,
    flag,
    ig,
    make_post,
    post_row,
    ready,
    rig,
    user_of,
    with_photo,
)

__all__ = ["env", "rig"]


async def make_link(env: Env, name: str = "Ana at Ramen Bar", **body: Any) -> dict[str, Any]:
    r = await env.req("POST", "/client-links", json={"name": name, **body})
    assert r.status_code == 201, r.text
    found: dict[str, Any] = r.json()
    return found


def token_of(link: dict[str, Any]) -> str:
    return str(link["url"]).rsplit("/c/", 1)[1]


async def opened(env: Env, token: str) -> httpx.Response:
    """As the client does it: no cookie, no key."""
    return await env.client.get(f"/v1/client-reviews/{token}")


async def decide(env: Env, token: str, post: Any, version: int = 1) -> httpx.Response:
    return await env.client.post(
        f"/v1/client-reviews/{token}/posts/{post}/approve", json={"base_version": version}
    )


async def write(
    env: Env, token: str, post: Any, body: str = "Use the red bowl", version: int = 1
) -> httpx.Response:
    return await env.client.post(
        f"/v1/client-reviews/{token}/posts/{post}/comments",
        json={"base_version": version, "body": body},
    )


class TestFR_G5:
    async def test_fr_g5_a_client_sees_the_brands_open_posts_and_nothing_internal(
        self, env: Env, rig: Any
    ) -> None:
        await ready(env)
        waiting = await with_photo(env, rig, days=3)
        blocked = await with_photo(env, rig, days=2, flags=[flag("banned_word", "block")])
        approved = await with_photo(env, rig, days=1, status="approved")
        await make_post(env, status="rejected")
        await make_post(env, days=-1)
        await make_post(env, brand_id=await make_brand(env.c.engine, env.c.workspace_id, None))
        link = await make_link(env)
        assert link["last_opened_at"] is None
        r = await opened(env, token_of(link))
        assert r.status_code == 200, r.text
        page = r.json()
        assert set(page) == {"name", "brand", "timezone", "expires_at", "posts"}
        assert page["name"] == "Ana at Ramen Bar"
        assert [(p["id"], p["approved"], p["can_approve"]) for p in page["posts"]] == [
            (str(blocked), False, False),
            (str(waiting), False, True),
            (str(approved), True, False),
        ]
        assert not {"review_flags", "idea", "why_now", "pillar"} & set(page["posts"][0])
        (listed,) = (await env.req("GET", "/client-links")).json()["items"]
        assert listed["url"] == link["url"]
        assert listed["last_opened_at"] is not None

    async def test_fr_g5_a_client_approves_the_version_they_saw(self, env: Env, rig: Any) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        token = token_of(await make_link(env))
        assert (await edit(env, post, ig(text="A new text for the bowl"))).status_code == 200
        assert code(await decide(env, token, post)) == (409, "post_version_conflict")
        assert code(await decide(env, token, post, 2)) == (409, "post_blocked")  # checked again
        await sql(
            env.c.engine, "UPDATE post_variants SET review_flags = '[]' WHERE post_id = :p", p=post
        )
        r = await decide(env, token, post, 2)
        assert r.status_code == 200, r.text
        assert (r.json()["approved"], r.json()["version"]) == (True, 3)
        assert (await post_row(env, post))["status"] == "approved"
        event = (await events(env, post))[-1]
        assert (event["kind"], event["channel"], event["actor_id"], event["client"]) == (
            "approve",
            "client",
            None,
            "Ana at Ramen Bar",
        )
        assert code(await decide(env, token, post, 3)) == (409, "post_not_open")
        assert code(await write(env, token, post)) == (409, "post_not_open")

    async def test_fr_g5_a_comment_reaches_the_team_and_changes_nothing(
        self, env: Env, rig: Any
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        ana, ben = await make_link(env), await make_link(env, "Ben")
        r = await write(env, token_of(ana), post)
        assert r.status_code == 201, r.text
        assert (r.json()["author"], r.json()["body"]) == ("Ana at Ramen Bar", "Use the red bowl")
        row = await post_row(env, post)
        assert (row["status"], row["version"]) == ("needs_review", 1)
        shown = (await call(env, "GET", f"/v1/posts/{post}")).json()
        assert [(c["author"], c["body"]) for c in shown["comments"]] == [
            ("Ana at Ramen Bar", "Use the red bowl")
        ]
        (theirs,) = (await opened(env, token_of(ana))).json()["posts"]
        assert len(theirs["comments"]) == 1
        (other,) = (await opened(env, token_of(ben))).json()["posts"]
        assert other["comments"] == []  # another client's words are not theirs to read
        r = await call(env, "DELETE", f"/v1/client-links/{ana['id']}")
        assert r.status_code == 204
        shown = (await call(env, "GET", f"/v1/posts/{post}")).json()
        assert len(shown["comments"]) == 1  # it stays when the link goes

    @pytest.mark.parametrize("body", ["", "   ", "x" * 1001, "a\x00b"])
    async def test_fr_g5_a_bad_comment_is_refused(self, env: Env, rig: Any, body: str) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        token = token_of(await make_link(env))
        assert (await write(env, token, post, body)).status_code == 422

    async def test_fr_g5_comments_are_limited_per_link(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(client_links, "COMMENTS_PER_DAY", 1)
        await ready(env)
        post = await with_photo(env, rig)
        token = token_of(await make_link(env))
        assert (await write(env, token, post)).status_code == 201
        assert code(await write(env, token, post)) == (429, "rate_limited")
        assert len(await rows(env.c.engine, "SELECT id FROM post_comments")) == 1

    async def test_fr_g5_a_comment_holds_autopilot(
        self, env: Env, rig: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        await env.save_strategy(autopilot=True)
        announced, fresh = await with_photo(env, rig), await with_photo(env, rig, days=4)
        token = token_of(await make_link(env))
        await sql(
            env.c.engine,
            "UPDATE posts SET auto_approve_at = now() - interval '1 minute' WHERE id = :p",
            p=announced,
        )
        for post in (announced, fresh):
            assert (await write(env, token, post)).status_code == 201
        assert (await post_row(env, announced))["auto_approve_at"] is None
        assert await autopilot.run(env.c.engine) == 0
        query = "SELECT id FROM jobs WHERE type = 'autopilot_notice'"
        assert await rows(env.c.engine, query) == []
        assert (await post_row(env, announced))["status"] == "needs_review"

    async def test_fr_g5_a_link_reaches_only_its_brand(self, env: Env, rig: Any) -> None:
        await ready(env)
        other = await make_brand(env.c.engine, env.c.workspace_id, None)
        foreign = await make_post(env, brand_id=other)
        token = token_of(await make_link(env))
        for r in (await decide(env, token, foreign), await write(env, token, foreign)):
            assert code(r) == (404, "post_not_found")

    async def test_fr_g5_it_expires_and_a_changed_token_never_works(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        token = token_of(await make_link(env, days=1))
        head, _, sig = token.split(".")
        flipped = ("A" if sig[0] != "A" else "B") + sig[1:]
        for bad in (
            f"{head}.c.{flipped}",
            f"{head}.a.{sig}",
            f"{uuid.uuid4().hex}.c.{sig}",
            head,
            "é.c.x",
            "x" * 500,
        ):
            assert code(await opened(env, bad)) == (404, "client_link_not_found")
        # Not an approval email's token either, though the same key signs both.
        r = await env.client.post(f"/v1/approval-links/{token}", json={})
        assert code(r) == (404, "approval_link_not_found")
        later = datetime.now(UTC) + timedelta(days=1, minutes=1)
        monkeypatch.setattr(client_links, "now", lambda: later)
        assert code(await opened(env, token)) == (410, "client_link_expired")

    async def test_fr_g5_a_removed_link_stops_and_both_are_audited(
        self, env: Env, rig: Any
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        link = await make_link(env)
        token = token_of(link)
        assert (await call(env, "DELETE", f"/v1/client-links/{link['id']}")).status_code == 204
        for r in (
            await opened(env, token),
            await decide(env, token, post),
            await write(env, token, post),
        ):
            assert code(r) == (404, "client_link_not_found")
        query = "SELECT action FROM audit_events WHERE action LIKE 'client_link%' ORDER BY id"
        assert [e["action"] for e in await rows(env.c.engine, query)] == [
            "client_link.created",
            "client_link.removed",
        ]

    async def test_fr_g5_a_maker_who_may_no_longer_approve_loses_their_links_for_good(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(client_links, "MAX_LINKS", 1)
        await ready(env)
        token = token_of(await make_link(env))
        user = await user_of(env)
        (member,) = await rows(
            env.c.engine, "SELECT id FROM memberships WHERE user_id = :u", u=user
        )
        owner = await env.c.sign_in("owner")
        for role in ("admin", "viewer", "editor"):
            r = await call(
                env, "PATCH", f"/v1/memberships/{member['id']}", {"role": role}, token=owner
            )
            assert r.status_code == 200, r.text
            works = role == "admin"  # still may approve; once lost, a promotion revives nothing
            assert (await opened(env, token)).status_code == (200 if works else 404)
        query = "SELECT count(*) AS n FROM audit_events WHERE action = 'client_link.removed'"
        assert (await rows(env.c.engine, query))[0]["n"] == 1
        r = await env.req("POST", "/client-links", json={"name": "Ben"}, token=owner)
        assert r.status_code == 201, r.text  # nothing left behind counts

    async def test_fr_g5_a_link_left_behind_stays_shut_and_can_be_removed(self, env: Env) -> None:
        await ready(env)
        link = await make_link(env)
        user = await user_of(env)
        await sql(env.c.engine, "UPDATE memberships SET role = 'viewer' WHERE user_id = :u", u=user)
        assert code(await opened(env, token_of(link))) == (404, "client_link_not_found")
        owner = await env.c.sign_in("owner")
        (listed,) = (await env.req("GET", "/client-links", token=owner)).json()["items"]
        assert listed["id"] == link["id"]

    async def test_fr_g5_a_blocked_post_never_says_which_check_it_failed(
        self, env: Env, rig: Any
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig, flags=[flag("banned_word", "block")])
        r = await decide(env, token_of(await make_link(env)), post)
        assert code(r) == (409, "post_blocked")
        assert "banned_word" not in r.text
        assert not r.json()["error"]["details"]

    async def test_fr_g5_one_link_can_only_ask_so_often(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("app.services.rate_limit.REQUEST_BUCKET_CAPACITY", 2)
        await ready(env)
        token = token_of(await make_link(env))
        assert [(await opened(env, token)).status_code for _ in range(3)] == [200, 200, 429]

    async def test_fr_g5_removing_a_member_ends_their_links(self, env: Env) -> None:
        await ready(env)
        token = token_of(await make_link(env))
        user = await user_of(env)
        (member,) = await rows(
            env.c.engine, "SELECT id FROM memberships WHERE user_id = :u", u=user
        )
        owner = await env.c.sign_in("owner")
        r = await call(env, "DELETE", f"/v1/memberships/{member['id']}", token=owner)
        assert r.status_code == 204, r.text
        assert await rows(env.c.engine, "SELECT id FROM client_links") == []
        assert code(await opened(env, token)) == (404, "client_link_not_found")

    async def test_fr_l5_a_workspace_being_deleted_closes_its_links(self, env: Env) -> None:
        await ready(env)
        token = token_of(await make_link(env))
        await sql(
            env.c.engine,
            "UPDATE workspaces SET delete_after = now() + interval '1 day' WHERE id = :w",
            w=env.c.workspace_id,
        )
        assert code(await opened(env, token)) == (404, "client_link_not_found")

    async def test_fr_g5_viewers_and_api_keys_never_see_a_link(self, env: Env) -> None:
        await ready(env)
        link = await make_link(env)
        viewer = await env.c.sign_in("viewer")
        r = await env.req("GET", "/client-links", token=viewer)
        assert r.status_code == 403
        owner = await env.c.sign_in("owner")
        made = await env.client.post(
            f"/v1/workspaces/{env.c.workspace_id}/api-keys",
            json={"name": "Key", "role": "admin"},
            headers=as_(owner),
        )
        key = {"Authorization": f"Bearer {made.json()['key']}"}
        r = await env.client.get(f"{env.url}/client-links", headers=key)
        assert code(r) == (403, "forbidden")
        r = await env.client.delete(f"/v1/client-links/{link['id']}", headers=key)
        assert code(r) == (403, "forbidden")

    async def test_fr_g5_a_brand_has_a_limited_number_of_links(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(client_links, "MAX_LINKS", 1)
        await ready(env)
        await make_link(env)
        r = await env.req("POST", "/client-links", json={"name": "Ben"})
        assert code(r) == (409, "too_many_client_links")

    @pytest.mark.parametrize(
        "body", [{"name": " "}, {"name": "A", "days": 0}, {"name": "A", "days": 91}]
    )
    async def test_fr_g5_a_bad_link_is_refused(self, env: Env, body: dict[str, Any]) -> None:
        assert (await env.req("POST", "/client-links", json=body)).status_code == 422
