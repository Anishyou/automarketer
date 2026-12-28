"""Members, invites (FR-A5) and the audit log (FR-A6)."""

import asyncio
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import hash_password, hash_token
from app.domain.accounts import Invite, Membership, Role, User, Workspace
from app.domain.audit import AuditEvent
from app.providers.email.base import EmailError
from app.providers.email.fake import FakeEmailProvider
from app.services import audit, auth, invites, retention
from tests.conftest import Committed
from tests.helpers import SignIn, as_

PASSWORD = "correct horse battery"  # noqa: S105
LEE = "lee@example.com"


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


class Team:
    """One workspace, managed by a signed-in owner."""

    def __init__(
        self, client: AsyncClient, db: AsyncSession, workspace: Any, owner: str, sign_in: SignIn
    ) -> None:
        self.client, self.db, self.sign_in = client, db, sign_in
        self.id: uuid.UUID = workspace.id
        self.url = f"/v1/workspaces/{workspace.id}"
        self.headers = as_(owner)
        self.outbox = FakeEmailProvider()
        client._transport.app.state.email = self.outbox  # type: ignore[attr-defined]

    async def invite(self, email: str = LEE, role: str = "editor") -> Response:
        return await self.client.post(
            f"{self.url}/invites", json={"email": email, "role": role}, headers=self.headers
        )

    async def token(self, email: str = LEE, role: str = "editor") -> str:
        assert (await self.invite(email, role)).status_code == 201
        found = re.search(r"/invite/([\w-]+)\n", self.outbox.sent[-1].text)
        assert found is not None
        return found[1]

    async def accept(self, token: str, password: str = PASSWORD) -> Response:
        response = await self.client.post(
            f"/v1/invite-links/{token}/accept", json={"password": password}
        )
        self.client.cookies.clear()
        return response

    async def members(self) -> dict[str, Any]:
        response = await self.client.get(f"{self.url}/members", headers=self.headers)
        assert response.status_code == 200, response.text
        out: dict[str, Any] = response.json()
        return out

    async def member(self, email: str) -> dict[str, Any]:
        found: dict[str, Any] = next(
            m for m in (await self.members())["items"] if m["email"] == email
        )
        return found

    async def join(self, email: str = LEE, role: str = "editor") -> dict[str, Any]:
        assert (await self.accept(await self.token(email, role))).status_code == 200
        return await self.member(email)

    async def events(self, **params: Any) -> list[dict[str, Any]]:
        response = await self.client.get(f"{self.url}/audit", params=params, headers=self.headers)
        assert response.status_code == 200, response.text
        items: list[dict[str, Any]] = response.json()["items"]
        return items

    async def actions(self) -> list[str]:
        return [e["action"] for e in await self.events()]


@pytest.fixture
async def team(
    auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
) -> Team:
    return Team(auth_client, db_session, workspace, await sign_in("owner"), sign_in)


class TestFR_A5:
    async def test_fr_a5_a_new_person_joins_through_the_emailed_link(self, team: Team) -> None:
        invited = await team.invite("  Lee@Example.com ", "editor")
        assert invited.status_code == 201
        assert set(invited.json()) == {"id", "email", "role", "expires_at"}
        email = team.outbox.sent[-1]
        assert email.to == LEE
        assert "invited you to join Nori Kitchen on AutoMarketer as an editor." in email.text
        token = await team.token()
        assert token not in invited.text
        view = await team.client.get(f"/v1/invite-links/{token}")
        assert view.status_code == 200
        shown = view.json()
        assert shown["inviter"].endswith("@example.com")
        assert (shown["workspace_name"], shown["email"], shown["role"], shown["has_account"]) == (
            "Nori Kitchen",
            LEE,
            "editor",
            False,
        )
        accepted = await team.client.post(
            f"/v1/invite-links/{token}/accept", json={"password": PASSWORD}
        )
        assert accepted.status_code == 200
        assert accepted.json()["memberships"] == [
            {
                "workspace_id": str(team.id),
                "workspace_name": "Nori Kitchen",
                "role": "editor",
                "delete_after": None,
            }
        ]
        assert (await team.client.get("/v1/me")).json()["email"] == LEE  # signed in
        team.client.cookies.clear()
        assert (await team.member(LEE))["role"] == "editor"
        assert (await team.members())["invites"] == []
        login = {"email": LEE, "password": PASSWORD}
        assert (await team.client.post("/v1/auth/login", json=login)).status_code == 200

    async def test_fr_a5_an_existing_account_joins_with_its_own_password(self, team: Team) -> None:
        creds = {"email": LEE, "password": PASSWORD}
        assert (await team.client.post("/v1/auth/signup", json=creds)).status_code == 201
        team.client.cookies.clear()
        token = await team.token()
        assert (await team.client.get(f"/v1/invite-links/{token}")).json()["has_account"] is True
        wrong = await team.accept(token, "not the password")
        assert code(wrong) == (401, "invalid_credentials")
        assert "set-cookie" not in wrong.headers
        accepted = await team.accept(token)
        assert [m["workspace_name"] for m in accepted.json()["memberships"]] == [
            "My workspace",
            "Nori Kitchen",
        ]

    async def test_fr_a5_a_link_does_not_get_round_the_login_limit(self, team: Team) -> None:
        creds = {"email": LEE, "password": PASSWORD}
        await team.client.post("/v1/auth/signup", json=creds)
        team.client.cookies.clear()
        token = await team.token()
        for _ in range(auth.LOGIN_LIMIT - 1):
            assert (await team.accept(token, "not the password")).status_code == 401
        assert code(await team.accept(token, "not the password")) == (429, "rate_limited")
        assert code(await team.accept(token)) == (429, "rate_limited")

    async def test_fr_a5_a_link_works_once(self, team: Team) -> None:
        token = await team.token()
        assert (await team.accept(token)).status_code == 200
        assert code(await team.accept(token)) == (404, "invite_not_found")

    async def test_fr_a5_concurrent_accepts_join_once(self, committed: Committed) -> None:
        email = f"{uuid.uuid4().hex}@committed.test"
        token = uuid.uuid4().hex
        async with AsyncSession(committed.engine) as s:
            s.add(User(email=email, password_hash=hash_password(PASSWORD)))
            s.add(
                Invite(
                    workspace_id=committed.workspace_id,
                    email=email,
                    role=Role.editor,
                    token_hash=hash_token(token),
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
            await s.commit()

        async def accept() -> int:
            async with AsyncSession(committed.engine, expire_on_commit=False) as s:
                try:
                    await invites.accept(s, token, PASSWORD)
                except AppError as exc:
                    return exc.status
                return 200

        assert sorted(await asyncio.gather(accept(), accept())) == [200, 404]
        async with AsyncSession(committed.engine) as s:
            joined = await s.scalars(
                select(Membership).where(Membership.workspace_id == committed.workspace_id)
            )
            assert len(list(joined)) == 1

    async def test_fr_a5_expired_unknown_and_replaced_links_are_refused(self, team: Team) -> None:
        first = await team.token()
        second = await team.token(role="viewer")  # the same address again
        assert len((await team.members())["invites"]) == 1
        await team.db.execute(update(Invite).values(expires_at=datetime.now(UTC)))
        for token, answer in {
            first: (404, "invite_not_found"),
            "made-up": (404, "invite_not_found"),
            "x" * 5000: (404, "invite_not_found"),
            second: (410, "invite_expired"),
        }.items():
            assert code(await team.client.get(f"/v1/invite-links/{token}")) == answer
            assert code(await team.accept(token)) == answer
            assert code(await team.client.post(f"/v1/invite-links/{token}/decline")) == answer
        assert await team.db.scalar(select(User).where(User.email == LEE)) is None

    async def test_fr_a5_the_link_is_stored_hashed_and_never_logged(
        self, team: Team, capsys: pytest.CaptureFixture[str]
    ) -> None:
        token = await team.token()
        stored = (await team.db.execute(select(Invite.__table__))).all()
        assert [r.token_hash for r in stored if r.workspace_id == team.id] == [hash_token(token)]
        await team.client.get(f"/v1/invite-links/{token}")
        await team.accept(token)
        logged = capsys.readouterr().out
        assert "/v1/invite-links/{token}/accept" in logged
        assert token not in logged

    async def test_fr_a5_decline_and_cancel_stop_the_link(self, team: Team) -> None:
        declined = await team.token()
        response = await team.client.post(f"/v1/invite-links/{declined}/decline")
        assert response.status_code == 204
        assert code(await team.accept(declined)) == (404, "invite_not_found")
        cancelled = await team.token()
        (invite,) = (await team.members())["invites"]
        url = f"/v1/invites/{invite['id']}"
        assert (await team.client.delete(url, headers=team.headers)).status_code == 204
        assert code(await team.accept(cancelled)) == (404, "invite_not_found")
        assert (await team.actions())[:4] == [
            "invite.cancelled",
            "member.invited",
            "invite.declined",
            "member.invited",
        ]

    async def test_fr_a5_an_invites_role_can_change_before_it_is_accepted(self, team: Team) -> None:
        token = await team.token(role="viewer")
        (invite,) = (await team.members())["invites"]
        changed = await team.client.patch(
            f"/v1/invites/{invite['id']}", json={"role": "admin"}, headers=team.headers
        )
        assert (changed.status_code, changed.json()["role"]) == (200, "admin")
        await team.accept(token)
        assert (await team.member(LEE))["role"] == "admin"

    async def test_fr_a5_a_member_cannot_be_invited_again(self, team: Team) -> None:
        await team.join()
        again = await team.invite()
        assert code(again) == (409, "already_member")
        assert again.json()["error"]["message"] == f"{LEE} is already in this workspace."

    async def test_fr_a5_an_email_that_fails_leaves_no_invite(self, team: Team) -> None:
        class Broken(FakeEmailProvider):
            async def send(self, email: Any) -> None:
                raise EmailError("down")

        team.client._transport.app.state.email = Broken()  # type: ignore[attr-defined]
        assert code(await team.invite()) == (502, "email_failed")

    async def test_fr_a5_invite_emails_are_capped_per_day(
        self, team: Team, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(invites, "DAILY_LIMIT", 1)
        await team.token()
        assert code(await team.invite("ann@example.com")) == (429, "too_many_invites")
        assert len(team.outbox.sent) == 1

    @pytest.mark.parametrize(
        "body",
        [
            {"email": "nope", "role": "editor"},
            {"email": LEE, "role": "owner"},
            {"email": LEE},
            {"email": LEE, "role": "editor", "extra": 1},
        ],
    )
    async def test_fr_a5_invalid_invites_are_422(self, body: dict[str, Any], team: Team) -> None:
        response = await team.client.post(f"{team.url}/invites", json=body, headers=team.headers)
        assert code(response) == (422, "validation_error")
        assert team.outbox.sent == []


class TestFR_A3:
    @pytest.mark.parametrize("role", ["editor", "viewer"])
    async def test_fr_a3_members_see_the_team_and_only_managers_change_it(
        self, role: str, team: Team
    ) -> None:
        lee = await team.join()
        headers = as_(await team.sign_in(role))
        seen = await team.client.get(f"{team.url}/members", headers=headers)
        assert LEE in [m["email"] for m in seen.json()["items"]]
        url = f"/v1/memberships/{lee['id']}"
        for response in (
            await team.client.patch(url, json={"role": "admin"}, headers=headers),
            await team.client.delete(url, headers=headers),
        ):
            assert code(response) == (403, "forbidden")

    async def test_fr_a3_a_changed_role_applies_to_the_next_request(self, team: Team) -> None:
        headers = as_(await team.sign_in("editor"))
        me = (await team.client.get("/v1/me", headers=headers)).json()
        member = await team.member(me["email"])
        assert code(await team.client.get(f"{team.url}/audit", headers=headers))[0] == 403
        changed = await team.client.patch(
            f"/v1/memberships/{member['id']}", json={"role": "admin"}, headers=team.headers
        )
        assert (changed.status_code, changed.json()["role"]) == (200, "admin")
        assert (await team.client.get(f"{team.url}/audit", headers=headers)).status_code == 200

    async def test_fr_a3_a_removed_member_and_their_keys_lose_access(self, team: Team) -> None:
        headers = as_(await team.sign_in("admin"))
        me = (await team.client.get("/v1/me", headers=headers)).json()
        body = {"name": "Mine", "role": "admin"}
        made = await team.client.post(f"{team.url}/api-keys", json=body, headers=headers)
        key = {"Authorization": f"Bearer {made.json()['key']}"}
        assert (await team.client.get(team.url, headers=key)).status_code == 200
        member = await team.member(me["email"])
        removed = await team.client.delete(f"/v1/memberships/{member['id']}", headers=team.headers)
        assert removed.status_code == 204
        assert code(await team.client.get(team.url, headers=headers))[0] == 404
        assert code(await team.client.get(team.url, headers=key)) == (401, "unauthenticated")
        team.db.add(Membership(workspace_id=team.id, user_id=uuid.UUID(me["id"]), role=Role.viewer))
        await team.db.flush()  # back in: the old key stays revoked
        assert (await team.client.get(team.url, headers=key)).status_code == 401

    async def test_fr_a3_a_removed_members_open_invites_stop_working(self, team: Team) -> None:
        admin = as_(await team.sign_in("admin"))
        me = (await team.client.get("/v1/me", headers=admin)).json()
        kept = await team.token("ann@example.com")
        owner, team.headers = team.headers, admin
        token = await team.token()
        team.headers = owner
        member = await team.member(me["email"])
        await team.client.delete(f"/v1/memberships/{member['id']}", headers=owner)
        assert (await team.client.get(f"/v1/invite-links/{token}")).status_code == 404
        assert (await team.client.get(f"/v1/invite-links/{kept}")).status_code == 200
        assert (await team.actions())[:2] == ["member.removed", "invite.cancelled"]

    async def test_fr_a3_the_owner_cannot_be_changed_or_removed(self, team: Team) -> None:
        owner = next(m for m in (await team.members())["items"] if m["role"] == "owner")
        url = f"/v1/memberships/{owner['id']}"
        headers = as_(await team.sign_in("admin"))
        for response in (
            await team.client.patch(url, json={"role": "viewer"}, headers=headers),
            await team.client.delete(url, headers=headers),
            await team.client.delete(url, headers=team.headers),
        ):
            assert code(response) == (409, "owner_fixed")

    async def test_fr_a3_an_api_key_cannot_manage_people(self, team: Team) -> None:
        body = {"name": "Admin key", "role": "admin"}
        made = await team.client.post(f"{team.url}/api-keys", json=body, headers=team.headers)
        key = {"Authorization": f"Bearer {made.json()['key']}"}
        for method, path in (("GET", "members"), ("POST", "invites")):
            response = await team.client.request(method, f"{team.url}/{path}", headers=key)
            assert code(response) == (403, "forbidden")


class TestFR_A6:
    async def test_fr_a6_records_who_did_what(self, team: Team) -> None:
        lee = await team.join()
        await team.client.patch(
            f"/v1/memberships/{lee['id']}", json={"role": "viewer"}, headers=team.headers
        )
        body = {"name": "Zapier", "role": "viewer"}
        made = await team.client.post(f"{team.url}/api-keys", json=body, headers=team.headers)
        await team.client.delete(f"/v1/api-keys/{made.json()['id']}", headers=team.headers)
        login = {"email": LEE, "password": PASSWORD}
        await team.client.post("/v1/auth/login", json=login)
        team.client.cookies.clear()
        await team.client.delete(f"/v1/memberships/{lee['id']}", headers=team.headers)
        events = await team.events()
        assert [(e["action"], e["actor"] == LEE) for e in events] == [
            ("member.removed", False),
            ("login", True),
            ("api_key.revoked", False),
            ("api_key.created", False),
            ("member.role_changed", False),
            ("login", True),  # accepting signs in
            ("member.joined", True),
            ("member.invited", False),
        ]
        changed, created = events[4], events[3]
        assert changed["details"] == {"member": LEE, "role": "viewer", "previous": "editor"}
        assert created["details"]["key"] == "Zapier"
        assert made.json()["key"] not in str(events)
        assert all(e["api_key"] is None for e in events)

    async def test_fr_a6_a_failed_login_and_an_unchanged_role_record_nothing(
        self, team: Team
    ) -> None:
        lee = await team.join()
        before = await team.actions()
        wrong = {"email": LEE, "password": "not the password"}
        await team.client.post("/v1/auth/login", json=wrong)
        await team.client.patch(
            f"/v1/memberships/{lee['id']}", json={"role": "editor"}, headers=team.headers
        )
        assert await team.actions() == before

    async def test_fr_a6_is_paginated_newest_first(self, team: Team) -> None:
        for n in range(5):
            audit.record(team.db, team.id, "login", None, member=str(n))
            await team.db.flush()
        seen: list[str] = []
        cursor = None
        for size in (2, 2, 1):
            response = await team.client.get(
                f"{team.url}/audit",
                params={"limit": 2} | ({"cursor": cursor} if cursor else {}),
                headers=team.headers,
            )
            page = response.json()
            assert len(page["items"]) == size
            seen += [e["details"]["member"] for e in page["items"]]
            cursor = page["next_cursor"]
        assert (seen, cursor) == (["4", "3", "2", "1", "0"], None)

    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 200), ("admin", 200), ("editor", 403), ("viewer", 403)]
    )
    async def test_fr_a6_only_owners_and_admins_read_it(
        self, role: str, status: int, team: Team
    ) -> None:
        headers = as_(await team.sign_in(role))
        response = await team.client.get(f"{team.url}/audit", headers=headers)
        assert response.status_code == status

    async def test_fr_a6_names_the_api_key_that_acted(self, team: Team) -> None:
        body = {"name": "Zapier", "role": "editor"}
        made = await team.client.post(f"{team.url}/api-keys", json=body, headers=team.headers)
        key = {"Authorization": f"Bearer {made.json()['key']}"}
        brand, slot, post = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        for statement in (
            "INSERT INTO brands (id, workspace_id) VALUES (:b, :w)",
            "INSERT INTO calendar_slots (id, workspace_id, brand_id, platform, starts_at, pillar,"
            " format, idea, why_now, cites_kind, cites_label) VALUES (:s, :w, :b, 'instagram',"
            " now(), 'p', 'image', 'i', 'w', 'season', 'winter')",
            "INSERT INTO posts (id, workspace_id, brand_id, slot_id, status)"
            " VALUES (:p, :w, :b, :s, 'failed')",
            "INSERT INTO post_variants (id, workspace_id, post_id, platform, text, hashtags,"
            " alt_text, language, visual_source, ai_generated, visual_reason, review_flags)"
            " VALUES (gen_random_uuid(), :w, :p, 'instagram', 't', '[]', '', 'en', 'none',"
            " false, '', '[]')",
        ):
            wanted = {"b": brand, "s": slot, "p": post, "w": team.id}
            used = {k: v for k, v in wanted.items() if re.search(rf":{k}\b", statement)}
            await team.db.execute(text(statement), used)
        response = await team.client.post(f"/v1/posts/{post}/publish-now", headers=key)
        assert response.status_code == 200, response.text
        event = (await team.events())[0]
        assert (event["action"], event["api_key"]) == ("post.publish_requested", "Zapier")
        assert event["details"] == {"post_id": str(post)}

    async def test_fr_a6_is_kept_for_a_year(self, scratch_engine: Any) -> None:
        async with AsyncSession(scratch_engine) as s:
            ws = Workspace(name="W")
            s.add(ws)
            await s.flush()
            for days in (364, 366):
                at = datetime.now(UTC) - timedelta(days=days)
                s.add(AuditEvent(workspace_id=ws.id, action="login", created_at=at))
            await s.commit()
        counts, _ = await retention.purge(scratch_engine, None)  # type: ignore[arg-type]
        assert counts["audit_events"] == 1


async def test_fr_a5_sending_an_invite_does_not_block_the_workspaces_other_writes(
    committed: Committed,
) -> None:
    class Slow(FakeEmailProvider):
        async def send(self, email: Any) -> None:
            async with AsyncSession(committed.engine) as other:
                await other.execute(text("SET LOCAL lock_timeout = '1s'"))
                audit.record(other, committed.workspace_id, "login", None)
                await other.commit()
            await super().send(email)

    async with AsyncSession(committed.engine, expire_on_commit=False) as db:
        inviter = User(email=f"{uuid.uuid4().hex}@committed.test")
        db.add(inviter)
        await db.commit()
        invite = await invites.create(
            db, Slow(), committed.workspace_id, inviter.id, LEE, Role.editor
        )
    assert invite.email == LEE
