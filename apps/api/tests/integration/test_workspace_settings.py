"""Workspace settings (FR-L4): the default time zone, banned words and who gets approval emails."""

import json
import uuid
from typing import Any

import httpx
import pytest

from tests.helpers import as_
from tests.integration.test_calendar import Env, rows, scalar
from tests.integration.test_members import Team, code, team  # noqa: F401  (a fixture)
from tests.integration.test_post_generation import Rig, add_slot, go
from tests.integration.test_review import (  # noqa: F401  (env and rig are fixtures)
    edit,
    env,
    ig,
    ready,
    rig,
    run_jobs,
    variant,
)


async def patch(e: Env, body: dict[str, Any], role: str = "admin") -> httpx.Response:
    return await e.client.patch(
        f"/v1/workspaces/{e.c.workspace_id}", json=body, headers=as_(await e.c.sign_in(role))
    )


def flagged(row: dict[str, Any]) -> list[tuple[str, str | None]]:
    return [(f["code"], f["match"]) for f in row["review_flags"] if f["code"] == "banned_word"]


class TestTimezone:
    async def test_fr_l4_new_brands_start_in_the_workspaces_zone(
        self,
        env: Env,  # noqa: F811
    ) -> None:
        async def add() -> str:
            r = await env.client.post(
                f"/v1/workspaces/{env.c.workspace_id}/brands/manual",
                json={"name": "Nori", "description": "Ramen", "vertical": "restaurant"},
                headers=as_(env.token),
            )
            assert r.status_code == 202, r.text
            brand = await env.client.get(
                f"/v1/brands/{r.json()['brand_id']}", headers=as_(env.token)
            )
            zone: str = brand.json()["timezone"]
            return zone

        assert await add() == "UTC"
        r = await patch(env, {"timezone": "Asia/Tokyo"})
        assert (r.status_code, r.json()["timezone"]) == (200, "Asia/Tokyo")
        assert await add() == "Asia/Tokyo"
        assert (await patch(env, {"timezone": None})).json()["timezone"] is None
        assert await add() == "UTC"

    async def test_fr_l4_an_unknown_zone_is_422(self, env: Env) -> None:  # noqa: F811
        assert (await patch(env, {"timezone": "Mars/Olympus"})).status_code == 422


class TestBannedWords:
    async def test_fr_l4_words_are_trimmed_and_kept_once(self, env: Env) -> None:  # noqa: F811
        r = await patch(env, {"banned_words": [" cheap ", "Cheap", "best ever"]})
        assert r.status_code == 200, r.text
        assert r.json()["banned_words"] == ["Cheap", "best ever"]
        assert (await patch(env, {"name": "Nori Group"})).json()["banned_words"] == [
            "Cheap",
            "best ever",
        ]
        assert (await patch(env, {"banned_words": []})).json()["banned_words"] == []

    @pytest.mark.parametrize("words", [[""], ["a\x00b"], ["x" * 61], ["a"] * 201, "cheap"])
    async def test_fr_l4_bad_words_are_422(self, env: Env, words: Any) -> None:  # noqa: F811
        assert (await patch(env, {"banned_words": words})).status_code == 422

    @pytest.mark.parametrize("body", [{}, {"name": None}, {"banned_words": None}, {"x": 1}])
    async def test_fr_l4_a_change_of_nothing_is_422(
        self,
        env: Env,  # noqa: F811
        body: Any,
    ) -> None:
        assert (await patch(env, body)).status_code == 422

    async def test_fr_l4_an_editor_cannot_change_settings(self, env: Env) -> None:  # noqa: F811
        assert (await patch(env, {"banned_words": ["cheap"]}, role="editor")).status_code == 403

    async def test_fr_l4_the_writer_is_told_and_an_edit_with_a_banned_word_is_blocked(
        self,
        env: Env,  # noqa: F811
        rig: Rig,  # noqa: F811
    ) -> None:
        await ready(env)
        assert (await patch(env, {"banned_words": ["dirt cheap"]})).status_code == 200
        slot = await add_slot(env)
        await go(env, rig, slot)
        prompt = rig.text.calls[0]["prompt"]
        assert json.loads(prompt[prompt.index("{") :])["banned_words"] == ["dirt cheap"]
        post: uuid.UUID = await scalar(
            env.c.engine, "SELECT id FROM posts WHERE slot_id = :s", s=slot
        )
        assert flagged(await variant(env, post)) == []
        r = await edit(env, post, ig(text="Ramen, Dirt cheap tonight"))
        assert r.status_code == 200, r.text
        (check,) = await rows(
            env.c.engine, "SELECT id FROM jobs WHERE type = 'review_check' AND status = 'queued'"
        )
        await run_jobs(env, rig, check["id"])
        assert flagged(await variant(env, post)) == [("banned_word", "dirt cheap")]


class TestApprovalEmails:
    async def test_fr_l4_a_member_can_be_left_out_of_the_approval_emails(
        self,
        team: Team,  # noqa: F811
    ) -> None:
        lee = await team.join()
        assert lee["approval_emails"] is True
        url = f"/v1/memberships/{lee['id']}"
        r = await team.client.patch(url, json={"approval_emails": False}, headers=team.headers)
        assert (r.status_code, r.json()["approval_emails"], r.json()["role"]) == (
            200,
            False,
            "editor",
        )
        assert code(await team.client.patch(url, json={}, headers=team.headers))[0] == 422

    async def test_fr_l4_the_owners_emails_can_change_but_not_their_role(
        self,
        team: Team,  # noqa: F811
    ) -> None:
        owner = next(m for m in (await team.members())["items"] if m["role"] == "owner")
        url = f"/v1/memberships/{owner['id']}"
        off = await team.client.patch(url, json={"approval_emails": False}, headers=team.headers)
        assert off.json()["approval_emails"] is False
        both = {"approval_emails": True, "role": "admin"}
        assert code(await team.client.patch(url, json=both, headers=team.headers)) == (
            409,
            "owner_fixed",
        )
        assert (await team.member(owner["email"]))["approval_emails"] is False
