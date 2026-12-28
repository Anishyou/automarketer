"""One-tap approval links (FR-G7): the schema, the tap table, undo by link, expiry and membership,
and the public routes' input bounds. Links are written as rows here and their tokens built from
the spec's formula (req 7), so every test goes through the public routes."""

import base64
import hashlib
import hmac
import importlib
import inspect
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.security import hash_token, new_session_token
from app.core.settings import get_settings
from tests.conftest import Committed
from tests.helpers import SeededPost, accounts, as_, client_for, make_app, seed_post, sql
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_calendar import rows, scalar

KEY = "approval-link-key-for-the-tests-0123456789"
OTHER_KEY = "another-approval-link-key-0123456789abcdef"
WEB = "https://app.example.test"
UNDO = timedelta(minutes=10)
LATE = timedelta(minutes=10, seconds=1)
TAGS = ["ramen", "tonkotsu"]
LINK_FIELDS = (
    "state",
    "reason",
    "decision",
    "at",
    "by",
    "undo_until",
    "current_version",
    "changes",
    "brand",
    "timezone",
    "post",
)


def links_mod() -> Any:
    return importlib.import_module("app.services.approval.links")


def review_mod() -> Any:
    return importlib.import_module("app.services.review")


def compose(platform: str, body: str, hashtags: list[str]) -> str:
    out: str = importlib.import_module("app.services.post_generation").compose(
        platform, body, hashtags
    )
    return out


def sign(
    link_id: uuid.UUID, letter: str, post_version: int, expires_at: datetime, key: str = KEY
) -> str:
    """Req 7: "{link_id.hex}.{a|s}.{sig}", sig the unpadded base64url HMAC-SHA256(key,
    "{link_id.hex}.{a|s}.{post_version}.{int(expires_at.timestamp())}")."""
    message = f"{link_id.hex}.{letter}.{post_version}.{int(expires_at.timestamp())}"
    digest = hmac.new(key.encode(), message.encode(), hashlib.sha256).digest()
    return f"{link_id.hex}.{letter}.{base64.urlsafe_b64encode(digest).rstrip(b'=').decode()}"


def at(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


@dataclass
class Member:
    id: uuid.UUID
    email: str
    session: str


@dataclass
class Link:
    id: uuid.UUID
    post_version: int
    expires_at: datetime

    @property
    def approve(self) -> str:
        return sign(self.id, "a", self.post_version, self.expires_at)

    @property
    def skip(self) -> str:
        return sign(self.id, "s", self.post_version, self.expires_at)


async def add_member(c: Committed, role: str, prefix: str = "") -> Member:
    """A committed user with `role` in the committed workspace, and a session token."""
    mod = accounts()
    session = new_session_token()
    email = f"{prefix}{uuid.uuid4().hex}@committed.test"
    async with AsyncSession(c.engine, expire_on_commit=False) as s:
        u = mod.User(email=email)
        s.add(u)
        await s.flush()
        s.add(mod.Membership(workspace_id=c.workspace_id, user_id=u.id, role=mod.Role(role)))
        s.add(
            mod.UserSession(
                user_id=u.id,
                token_hash=hash_token(session),
                expires_at=datetime.now(UTC) + timedelta(days=14),
            )
        )
        await s.commit()
        return Member(uuid.UUID(str(u.id)), email, session)


def shown_of(post: SeededPost) -> dict[str, Any]:
    """What the email showed (req 3): the slot platform's text and hashtags, the time, the
    platforms and the image."""
    platforms = list(post.variants)
    return {
        "text": post.texts[platforms[0]],
        "hashtags": list(TAGS),
        "starts_at": post.starts_at.isoformat(),
        "platforms": platforms,
        "asset_id": str(post.asset_id) if post.asset_id is not None else None,
    }


async def add_link(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    post: SeededPost,
    member: Member,
    *,
    version: int = 1,
    expires_in: timedelta = timedelta(days=7),
    job_id: uuid.UUID | None = None,
) -> Link:
    mod = importlib.import_module("app.domain.approvals")
    expires_at = datetime.now(UTC).replace(microsecond=0) + expires_in
    row = mod.ApprovalLink(
        workspace_id=workspace_id,
        post_id=post.post_id,
        user_id=member.id,
        job_id=job_id,
        post_version=version,
        shown=shown_of(post),
        total=1,
        blocked=0,
        expires_at=expires_at,
        sent_at=datetime.now(UTC),
    )
    async with AsyncSession(engine, expire_on_commit=False) as s:
        s.add(row)
        await s.commit()
    return Link(uuid.UUID(str(row.id)), version, expires_at)


class Rig:
    """The app on the committed database, with the test key and web URL, and helpers for the
    tap routes and for app-side review actions."""

    def __init__(
        self, c: Committed, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.c, self.engine, self.client, self.monkeypatch = c, c.engine, client, monkeypatch

    async def member(self, role: str = "editor", prefix: str = "") -> Member:
        return await add_member(self.c, role, prefix)

    async def post(self, **kwargs: Any) -> SeededPost:
        kwargs.setdefault("status", "needs_review")
        return await seed_post(self.engine, self.c.workspace_id, **kwargs)

    async def link(self, post: SeededPost, member: Member, **kwargs: Any) -> Link:
        return await add_link(self.engine, self.c.workspace_id, post, member, **kwargs)

    async def tap(self, token: str, body: dict[str, Any] | None = None) -> httpx.Response:
        if body is None:
            return await self.client.post(f"/v1/approval-links/{token}")
        return await self.client.post(f"/v1/approval-links/{token}", json=body)

    async def undo(self, token: str) -> httpx.Response:
        return await self.client.post(f"/v1/approval-links/{token}/undo")

    def clock(self, when: datetime) -> None:
        """Pins the links module's and the review service's clocks (lesson 025)."""
        self.monkeypatch.setattr(links_mod(), "now", lambda: when)
        self.monkeypatch.setattr(review_mod(), "now", lambda: when)

    async def app(self, member: Member, method: str, path: str, body: Any = None) -> httpx.Response:
        r = await self.client.request(method, path, json=body, headers=as_(member.session))
        assert r.status_code == 200, r.text
        return r

    async def app_approve(self, member: Member, post_id: uuid.UUID, version: int) -> None:
        await self.app(member, "POST", f"/v1/posts/{post_id}/approve", {"base_version": version})

    async def app_undo(self, member: Member, post_id: uuid.UUID) -> None:
        await self.app(member, "POST", f"/v1/posts/{post_id}/undo")

    async def app_reject(self, member: Member, post_id: uuid.UUID, version: int) -> None:
        body = {"base_version": version, "reasons": ["tone"], "note": None}
        await self.app(member, "POST", f"/v1/posts/{post_id}/reject", body)

    async def app_edit(
        self, member: Member, post_id: uuid.UUID, version: int, platform: str, new_text: str
    ) -> None:
        """An app edit of one variant's text; the review check is taken as passed."""
        body = {"base_version": version, "variants": [{"platform": platform, "text": new_text}]}
        await self.app(member, "PATCH", f"/v1/posts/{post_id}", body)
        await sql(
            self.engine,
            "UPDATE post_variants SET review_flags = '[]'::jsonb WHERE post_id = :i",
            i=post_id,
        )

    async def link_row(self, link: Link) -> dict[str, Any]:
        (row,) = await rows(self.engine, "SELECT * FROM approval_links WHERE id = :i", i=link.id)
        return row

    async def post_row(self, post_id: uuid.UUID) -> dict[str, Any]:
        (row,) = await rows(self.engine, "SELECT * FROM posts WHERE id = :i", i=post_id)
        return row

    async def events(self, post_id: uuid.UUID) -> list[dict[str, Any]]:
        return await rows(
            self.engine, "SELECT * FROM review_events WHERE post_id = :i ORDER BY id", i=post_id
        )

    async def snapshot(self, link: Link, post_id: uuid.UUID) -> dict[str, Any]:
        """Everything a tap that decides nothing must leave as it was."""
        row = await self.link_row(link)
        p = await self.post_row(post_id)
        return {
            "link": {k: row[k] for k in ("used_at", "used_action", "used_version")},
            "post": (p["status"], p["version"]),
            "events": len(await self.events(post_id)),
        }


@asynccontextmanager
async def open_rig(c: Committed, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Rig]:
    # The API and get_settings() (worker side) share the key, as the env would make them.
    monkeypatch.setenv("APPROVAL_LINK_KEY", KEY)
    monkeypatch.setenv("PUBLIC_WEB_URL", WEB)
    get_settings.cache_clear()
    app = make_app(approval_link_key=KEY, public_web_url=WEB)

    async def override() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(c.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
    try:
        async with client_for(app) as client:
            client.base_url = httpx.URL("https://test")
            yield Rig(c, client, monkeypatch)
    finally:
        get_settings.cache_clear()


@pytest.fixture
async def rig(committed: Committed, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Rig]:
    async with open_rig(committed, monkeypatch) as r:
        yield r


def ok(r: httpx.Response, state: str) -> dict[str, Any]:
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    assert body["state"] == state, body
    return body


def error(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


class TestFR_G7_Schema:
    async def test_fr_g7_1_skipped_status_skip_event_and_default_channel(self, rig: Rig) -> None:
        post = await rig.post()
        await sql(rig.engine, "UPDATE posts SET status = 'skipped' WHERE id = :i", i=post.post_id)
        channel = await scalar(
            rig.engine,
            "INSERT INTO review_events (id, workspace_id, post_id, kind, version)"
            " VALUES (gen_random_uuid(), :w, :p, 'skip', 2) RETURNING channel",
            w=rig.c.workspace_id,
            p=post.post_id,
        )
        assert channel == "app"
        # The insert above ran in a connection that was not committed; this one commits.
        await sql(
            rig.engine,
            "INSERT INTO review_events (id, workspace_id, post_id, kind, version, channel)"
            " VALUES (gen_random_uuid(), :w, :p, 'skip', 2, 'email')",
            w=rig.c.workspace_id,
            p=post.post_id,
        )
        assert (await rig.post_row(post.post_id))["status"] == "skipped"

    async def test_fr_g7_1_checks_refuse_bad_values(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        bad = [
            (
                "INSERT INTO review_events (id, workspace_id, post_id, kind, version, channel)"
                " VALUES (gen_random_uuid(), :w, :p, 'approve', 2, 'sms')"
            ),
            "UPDATE brands SET digest = 'hourly' WHERE id = :b",
            "UPDATE brands SET quiet_start = '07:00' WHERE id = :b",
            "UPDATE brands SET quiet_end = '07:00' WHERE id = :b",
            "UPDATE brands SET quiet_start = '07:00', quiet_end = '07:00' WHERE id = :b",
            "UPDATE approval_links SET used_action = 'delete' WHERE id = :l",
        ]
        for statement in bad:
            with pytest.raises(IntegrityError):
                await sql(
                    rig.engine,
                    statement,
                    w=rig.c.workspace_id,
                    p=post.post_id,
                    b=post.brand_id,
                    l=link.id,
                )
        # The good values pass the same checks.
        await sql(
            rig.engine,
            "UPDATE brands SET digest = 'weekly', quiet_start = '22:00', quiet_end = '07:00'"
            " WHERE id = :b",
            b=post.brand_id,
        )
        await sql(
            rig.engine,
            "UPDATE approval_links SET used_action = 'skip' WHERE id = :l",
            l=link.id,
        )
        brand = await rows(
            rig.engine, "SELECT digest, digest_due_at FROM brands WHERE id = :b", b=post.brand_id
        )
        assert brand == [{"digest": "weekly", "digest_due_at": None}]


class TestFR_G7_TapTable:
    async def test_fr_g7_4_row_a_expired_link_is_410_with_details(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        before = await rig.snapshot(link, post.post_id)
        rig.clock(link.expires_at)
        r = await rig.tap(link.approve)
        assert error(r) == (410, "approval_link_expired")
        details = r.json()["error"]["details"]
        assert details["brand_name"] == "Your brand"
        assert at(details["expired_at"]) == link.expires_at
        assert details["waiting"] is True
        assert details["timezone"] == "UTC"
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_4_row_b_reload_within_the_window_keeps_the_decision(
        self, rig: Rig
    ) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        first = ok(await rig.tap(link.approve), "approved")
        before = await rig.snapshot(link, post.post_id)
        again = ok(await rig.tap(link.approve), "approved")
        assert at(again["undo_until"]) == at(first["undo_until"])
        assert at(again["at"]) == (await rig.link_row(link))["used_at"]
        assert await rig.snapshot(link, post.post_id) == before
        assert len(await rig.events(post.post_id)) == 1

    async def test_fr_g7_4_row_c_failed_post_opens_in_app(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        await sql(rig.engine, "UPDATE posts SET status = 'failed' WHERE id = :i", i=post.post_id)
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "open_in_app")
        assert body["reason"] == "failed"
        assert await rig.snapshot(link, post.post_id) == before

    @pytest.mark.parametrize(
        "status", ["approved", "scheduled", "publishing", "published", "exported"]
    )
    async def test_fr_g7_4_row_d_approved_elsewhere_is_already_approved(
        self, rig: Rig, status: str
    ) -> None:
        post = await rig.post()
        recipient, other = await rig.member(), await rig.member()
        link = await rig.link(post, recipient)
        await rig.app_approve(other, post.post_id, 1)
        await sql(
            rig.engine, "UPDATE posts SET status = :s WHERE id = :i", s=status, i=post.post_id
        )
        (approved,) = await rig.events(post.post_id)
        before = await rig.snapshot(link, post.post_id)
        for token in (link.approve, link.skip):
            body = ok(await rig.tap(token), "already_approved")
            assert at(body["at"]) == approved["created_at"]
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_4_row_e_own_decision_after_the_window_is_used(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.skip), "skipped")
        used_at = (await rig.link_row(link))["used_at"]
        rig.clock(used_at + LATE)
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "used")
        assert body["decision"] == "skip"
        assert at(body["at"]) == used_at
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_4_row_f_skipped_by_someone_else_is_used(self, rig: Rig) -> None:
        post = await rig.post()
        mine = await rig.link(post, await rig.member())
        theirs = await rig.link(post, await rig.member())
        ok(await rig.tap(theirs.skip), "skipped")
        (skipped,) = await rig.events(post.post_id)
        before = await rig.snapshot(mine, post.post_id)
        body = ok(await rig.tap(mine.approve), "used")
        assert body["decision"] == "skip"
        assert at(body["at"]) == skipped["created_at"]
        assert await rig.snapshot(mine, post.post_id) == before

    async def test_fr_g7_4_row_g_rejected_post_is_being_rewritten(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        rejecter = await rig.member()
        await rig.app_reject(rejecter, post.post_id, 1)
        (rejected,) = await rig.events(post.post_id)
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "open_in_app")
        assert body["reason"] == "rewriting"
        assert body["by"] == rejecter.email
        assert at(body["at"]) == rejected["created_at"]
        assert await rig.snapshot(link, post.post_id) == before

    @pytest.mark.parametrize("status", ["draft", "generating"])
    async def test_fr_g7_4_row_g_without_a_reject_event_has_no_by_or_at(
        self, rig: Rig, status: str
    ) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        await sql(
            rig.engine, "UPDATE posts SET status = :s WHERE id = :i", s=status, i=post.post_id
        )
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "open_in_app")
        assert (body["reason"], body["by"], body["at"]) == ("rewriting", None, None)
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_4_row_h_slot_passed_after_sending(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        passed = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
        await sql(
            rig.engine,
            "UPDATE calendar_slots SET starts_at = :t WHERE id = :i",
            t=passed,
            i=post.slot_id,
        )
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "open_in_app")
        assert body["reason"] == "past"
        assert at(body["at"]) == passed
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_4_row_i_a_version_other_than_the_posts_is_changed(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        other = await rig.member()
        await rig.app_edit(other, post.post_id, 1, "instagram", "Edited after the page, zx7q")
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve, {"action": "approve", "version": 1}), "changed")
        assert body["current_version"] == 2
        assert body["by"] == other.email
        assert body["at"] is not None
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_4_row_i_no_content_change_since_the_shown_version_decides(
        self, rig: Rig
    ) -> None:
        # Round 2: approve and undo change no content, so the version the page showed holds.
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        other = await rig.member()
        await rig.app_approve(other, post.post_id, 1)
        await rig.app_undo(other, post.post_id)
        ok(await rig.tap(link.approve, {"action": "approve", "version": 1}), "approved")
        p = await rig.post_row(post.post_id)
        assert (p["status"], p["version"]) == ("approved", 4)

    async def test_fr_g7_4_row_j_caption_edit_of_the_slot_platform(self, rig: Rig) -> None:
        post = await rig.post(platforms=("instagram", "facebook"))
        link = await rig.link(post, await rig.member())
        editor = await rig.member()
        new = "Tonkotsu ramen, now with a soft egg: 18 hours in the pot"
        await rig.app_edit(editor, post.post_id, 1, "instagram", new)
        (edited,) = await rig.events(post.post_id)
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "changed")
        assert [{k: c.get(k) for k in ("field", "before", "after")} for c in body["changes"]] == [
            {
                "field": "caption",
                "before": post.captions["instagram"],
                "after": compose("instagram", new, TAGS),
            }
        ]
        assert body["by"] == editor.email
        assert at(body["at"]) == edited["created_at"]
        assert body["current_version"] == 2
        assert body["post"]["caption"] == compose("instagram", new, TAGS)
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_4_row_j_edit_of_another_platform_is_other(self, rig: Rig) -> None:
        post = await rig.post(platforms=("instagram", "facebook"))
        link = await rig.link(post, await rig.member())
        editor = await rig.member()
        await rig.app_edit(editor, post.post_id, 1, "facebook", "A new Facebook text, zx7q")
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "changed")
        assert [{k: c.get(k) for k in ("field", "before", "after")} for c in body["changes"]] == [
            {"field": "other", "before": None, "after": None}
        ]
        assert body["by"] == editor.email
        assert body["current_version"] == 2
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_4_row_k_approve_decides_through_the_review_service(self, rig: Rig) -> None:
        post = await rig.post()
        recipient = await rig.member()
        link = await rig.link(post, recipient)
        r = await rig.tap(link.approve)
        body = ok(r, "approved")
        assert set(body) == set(LINK_FIELDS)
        assert set(body["post"]) == {
            "caption",
            "hashtags",
            "starts_at",
            "platforms",
            "photo_url",
            "photo_alt",
            "more_photos",
            "video_note",
        }
        (event,) = await rig.events(post.post_id)
        assert (event["kind"], event["channel"], event["actor_id"]) == (
            "approve",
            "email",
            recipient.id,
        )
        row = await rig.link_row(link)
        p = await rig.post_row(post.post_id)
        assert p["status"] == "approved"
        assert row["used_action"] == "approve"
        assert row["used_version"] == p["version"] == event["version"] == 2
        assert at(body["at"]) == event["created_at"]
        assert at(body["undo_until"]) == event["created_at"] + UNDO
        assert body["current_version"] == 2
        assert body["brand"] == {"id": str(post.brand_id), "name": "Your brand"}
        assert body["timezone"] == "UTC"
        assert body["post"]["caption"] == post.captions["instagram"]
        assert body["post"]["hashtags"] == TAGS
        assert at(body["post"]["starts_at"]) == post.starts_at
        assert body["post"]["platforms"] == ["instagram"]
        assert isinstance(body["post"]["photo_url"], str)
        assert body["post"]["photo_alt"] == "A bowl of tonkotsu ramen"
        # No ids but the brand's and no email address but `by`.
        for secret in (
            str(post.post_id),
            str(link.id),
            link.id.hex,
            str(recipient.id),
            recipient.email,
            str(post.slot_id),
        ):
            assert secret not in r.text

    async def test_fr_g7_4_row_k_skip_decides_through_the_review_service(self, rig: Rig) -> None:
        post = await rig.post()
        recipient = await rig.member()
        link = await rig.link(post, recipient)
        body = ok(await rig.tap(link.skip), "skipped")
        (event,) = await rig.events(post.post_id)
        assert (event["kind"], event["channel"], event["actor_id"]) == (
            "skip",
            "email",
            recipient.id,
        )
        row = await rig.link_row(link)
        p = await rig.post_row(post.post_id)
        assert p["status"] == "skipped"
        assert row["used_action"] == "skip"
        assert row["used_version"] == p["version"] == event["version"] == 2
        assert at(body["undo_until"]) == event["created_at"] + UNDO

    async def test_fr_g7_4_blocked_post_opens_in_app_and_leaves_the_link_unused(
        self, rig: Rig
    ) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        await sql(
            rig.engine,
            "UPDATE assets SET deleted_at = now() WHERE id = :i OR parent_id = :i",
            i=post.asset_id,
        )
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "open_in_app")
        assert body["reason"] == "blocked"
        assert await rig.snapshot(link, post.post_id) == before
        assert before["link"] == {"used_at": None, "used_action": None, "used_version": None}


class TestFR_G7_UsedLinks:
    async def test_fr_g7_5_the_same_approve_link_twice_then_after_the_window(
        self, rig: Rig
    ) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        first = ok(await rig.tap(link.approve), "approved")
        second = ok(await rig.tap(link.approve), "approved")
        assert at(second["undo_until"]) == at(first["undo_until"])
        (event,) = await rig.events(post.post_id)
        rig.clock(event["created_at"] + LATE)
        late = ok(await rig.tap(link.approve), "already_approved")
        assert at(late["at"]) == event["created_at"]
        assert len(await rig.events(post.post_id)) == 1

    async def test_fr_g7_5_skip_after_approve_on_the_same_email_is_already_approved(
        self, rig: Rig
    ) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.approve), "approved")
        (event,) = await rig.events(post.post_id)
        rig.clock(event["created_at"] + LATE)
        body = ok(await rig.tap(link.skip), "already_approved")
        assert at(body["at"]) == event["created_at"]
        assert (await rig.post_row(post.post_id))["status"] == "approved"

    async def test_fr_g7_5_approve_after_skip_past_the_window_is_used(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.skip), "skipped")
        (event,) = await rig.events(post.post_id)
        rig.clock(event["created_at"] + LATE)
        body = ok(await rig.tap(link.approve), "used")
        assert body["decision"] == "skip"
        assert (await rig.post_row(post.post_id))["status"] == "skipped"

    async def test_fr_g7_5_after_an_app_undo_the_same_link_approves_again(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.approve), "approved")
        await rig.app_undo(await rig.member(), post.post_id)
        ok(await rig.tap(link.approve), "approved")
        kinds = [(e["kind"], e["channel"]) for e in await rig.events(post.post_id)]
        assert kinds == [("approve", "email"), ("undo", "app"), ("approve", "email")]
        p = await rig.post_row(post.post_id)
        assert (p["status"], p["version"]) == ("approved", 4)
        assert (await rig.link_row(link))["used_version"] == 4


class TestFR_G7_StaleLinks:
    async def test_fr_g7_6_a_caption_edit_shows_the_diff_then_approves_that_version(
        self, rig: Rig
    ) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        editor = await rig.member()
        new = "Tonkotsu ramen, now with a soft egg: 18 hours in the pot"
        await rig.app_edit(editor, post.post_id, 1, "instagram", new)
        before = await rig.snapshot(link, post.post_id)
        body = ok(await rig.tap(link.approve), "changed")
        (change,) = body["changes"]
        assert change["field"] == "caption"
        assert change["before"] == post.captions["instagram"]
        assert change["after"] == compose("instagram", new, TAGS)
        assert body["by"] == editor.email
        assert body["current_version"] == 2
        assert await rig.snapshot(link, post.post_id) == before

        lower = ok(await rig.tap(link.approve, {"action": "approve", "version": 1}), "changed")
        assert lower["current_version"] == 2
        assert await rig.snapshot(link, post.post_id) == before

        ok(await rig.tap(link.approve, {"action": "approve", "version": 2}), "approved")
        p = await rig.post_row(post.post_id)
        assert (p["status"], p["version"]) == ("approved", 3)

    async def test_fr_g7_6_approve_and_undo_in_the_app_leave_the_link_valid(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        other = await rig.member()
        await rig.app_approve(other, post.post_id, 1)
        await rig.app_undo(other, post.post_id)
        assert (await rig.post_row(post.post_id))["version"] == 3
        ok(await rig.tap(link.approve), "approved")
        p = await rig.post_row(post.post_id)
        assert (p["status"], p["version"]) == ("approved", 4)


class TestFR_G7_ReviewRules:
    async def test_fr_g7_7_tap_approves_through_review_approve_with_the_post_locked(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        post = await rig.post()
        recipient = await rig.member()
        link = await rig.link(post, recipient)
        real = review_mod().approve
        seen: list[dict[str, Any]] = []
        lock_errors: list[BaseException | None] = []

        async def spy(*args: Any, **kwargs: Any) -> Any:
            bound = inspect.signature(real).bind(*args, **kwargs)
            bound.apply_defaults()
            seen.append(dict(bound.arguments))
            async with rig.engine.connect() as other:
                try:
                    await other.execute(
                        text("SELECT id FROM posts WHERE id = :i FOR UPDATE NOWAIT"),
                        {"i": post.post_id},
                    )
                    lock_errors.append(None)
                except DBAPIError as exc:
                    lock_errors.append(exc.orig.__cause__ if exc.orig is not None else exc)
            return await real(*args, **kwargs)

        monkeypatch.setattr(review_mod(), "approve", spy)
        ok(await rig.tap(link.approve), "approved")
        (call,) = seen
        assert call["channel"] == "email"
        assert call["version"] == 1
        assert call["post_id"] == post.post_id
        assert call["user_id"] == recipient.id
        not_available = importlib.import_module("asyncpg.exceptions").LockNotAvailableError
        (err,) = lock_errors
        assert isinstance(err, not_available), err


class TestFR_G7_UndoByLink:
    async def test_fr_g7_8_undo_within_the_window_then_skip(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.approve), "approved")
        undone = ok(await rig.undo(link.approve), "undone")
        p = await rig.post_row(post.post_id)
        assert (p["status"], p["version"]) == ("needs_review", 3)
        assert undone["current_version"] == 3
        events = await rig.events(post.post_id)
        assert [(e["kind"], e["channel"]) for e in events] == [
            ("approve", "email"),
            ("undo", "email"),
        ]
        row = await rig.link_row(link)
        assert (row["used_at"], row["used_action"], row["used_version"]) == (None, None, None)

        ok(await rig.tap(link.approve, {"action": "skip", "version": 3}), "skipped")
        p = await rig.post_row(post.post_id)
        assert (p["status"], p["version"]) == ("skipped", 4)
        assert (await rig.link_row(link))["used_action"] == "skip"

    async def test_fr_g7_8_undo_after_an_app_change_in_between_is_unavailable(
        self, rig: Rig
    ) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.approve), "approved")
        editor = await rig.member()
        await rig.app_undo(editor, post.post_id)
        await rig.app_edit(editor, post.post_id, 3, "instagram", "Edited after the undo, zx7q")
        before = await rig.snapshot(link, post.post_id)
        assert error(await rig.undo(link.approve)) == (409, "undo_unavailable")
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_8_undo_after_ten_minutes_is_unavailable(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.approve), "approved")
        (event,) = await rig.events(post.post_id)
        rig.clock(event["created_at"] + LATE)
        before = await rig.snapshot(link, post.post_id)
        r = await rig.undo(link.approve)
        assert error(r) == (409, "undo_unavailable")
        assert r.json()["error"]["message"] == "This can no longer be undone."
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_8_undo_on_an_unused_link_is_unavailable(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        before = await rig.snapshot(link, post.post_id)
        assert error(await rig.undo(link.approve)) == (409, "undo_unavailable")
        assert await rig.snapshot(link, post.post_id) == before


class TestFR_G7_ExpiryAndMembership:
    async def test_fr_g7_9_expired_used_link_with_the_post_waiting(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.approve), "approved")
        await rig.app_undo(await rig.member(), post.post_id)
        rig.clock(link.expires_at)
        r = await rig.tap(link.approve)
        assert error(r) == (410, "approval_link_expired")
        assert r.json()["error"]["details"]["waiting"] is True

    async def test_fr_g7_9_expired_link_of_an_approved_post_is_not_waiting(self, rig: Rig) -> None:
        post = await rig.post()
        await seed(rig.c, post.brand_id, profile(name="Nori Kitchen"))
        link = await rig.link(post, await rig.member())
        ok(await rig.tap(link.approve), "approved")
        rig.clock(link.expires_at + timedelta(seconds=1))
        r = await rig.tap(link.skip)
        assert error(r) == (410, "approval_link_expired")
        details = r.json()["error"]["details"]
        assert (details["brand_name"], details["waiting"]) == ("Nori Kitchen", False)

    async def test_fr_g7_9_brand_name_comes_from_the_profile(self, rig: Rig) -> None:
        post = await rig.post()
        await seed(rig.c, post.brand_id, profile(name="Nori Kitchen"))
        link = await rig.link(post, await rig.member())
        body = ok(await rig.tap(link.approve), "approved")
        assert body["brand"] == {"id": str(post.brand_id), "name": "Nori Kitchen"}

    @pytest.mark.parametrize("change", ["removed", "viewer"])
    async def test_fr_g7_9_recipient_who_can_no_longer_approve_gets_404(
        self, rig: Rig, change: str
    ) -> None:
        post = await rig.post()
        recipient = await rig.member()
        link = await rig.link(post, recipient)
        valid = ok(await rig.tap(link.approve), "approved")  # the token itself is good
        assert valid["current_version"] == 2
        await rig.app_undo(await rig.member(), post.post_id)
        if change == "removed":
            await sql(rig.engine, "DELETE FROM memberships WHERE user_id = :u", u=recipient.id)
        else:
            await sql(
                rig.engine,
                "UPDATE memberships SET role = 'viewer' WHERE user_id = :u",
                u=recipient.id,
            )
        before = await rig.snapshot(link, post.post_id)
        for r in (await rig.tap(link.approve), await rig.undo(link.approve)):
            assert error(r) == (404, "approval_link_not_found")
            assert r.json()["error"]["message"] == "This link doesn't work."
        assert await rig.snapshot(link, post.post_id) == before


class TestFR_G7_InputBounds:
    @pytest.mark.parametrize(
        "body",
        [
            {"version": 3},
            {"action": "delete"},
            {"action": "approve", "version": 0},
            {"action": "approve", "version": 2147483648},
            {"action": "approve", "colour": "red"},
        ],
        ids=["version_without_action", "unknown_action", "zero", "over_int32", "extra_key"],
    )
    async def test_fr_g7_10_bad_bodies_are_422(self, rig: Rig, body: dict[str, Any]) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        before = await rig.snapshot(link, post.post_id)
        r = await rig.tap(link.approve, body)
        assert error(r) == (422, "validation_error"), r.text
        assert await rig.snapshot(link, post.post_id) == before

    async def test_fr_g7_10_bare_zero_version_is_422(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        assert error(await rig.tap(link.approve, {"version": 0})) == (422, "validation_error")
