"""Tenant isolation (NFR-S5): the owner of workspace A can neither read nor change anything of
workspace B by id, on any route and for any workspace-owned table. The route, table and id-field
lists come from the app itself, so a new one that this sweep does not cover fails here.
Users without any workspace are covered in test_permissions."""

import json
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_token
from app.db.base import Base
from app.domain.accounts import ApiKey, Invite, Membership, Role, User, UserSession, Workspace
from app.domain.analytics import MetricSnapshot
from app.domain.approvals import ApprovalLink
from app.domain.assets import Asset
from app.domain.audit import AuditEvent
from app.domain.brands import Brand, BrandProfileVersion, CrawlPage
from app.domain.calendar import CalendarSlot
from app.domain.client_links import ClientLink, PostComment
from app.domain.jobs import Job
from app.domain.learnings import Learning
from app.domain.links import LinkClick, ShortLink
from app.domain.photo_requests import PhotoRequest
from app.domain.posts import Post, PostAlternative, PostVariant
from app.domain.publishing import PublishAttempt
from app.domain.reviews import ReviewEvent
from app.domain.social_accounts import AggregatorProfile, SocialAccount
from app.domain.strategy import Strategy
from app.domain.usage import UsageRecord
from app.domain.voice import VoicePost, VoiceProfile
from app.domain.webhooks import Webhook
from app.services.assets import RENDER_MODEL, RENDER_PROVIDER
from tests.api.test_route_protection import MUTATING, PUBLIC, SESSION_ONLY, operations
from tests.helpers import as_, make_app
from tests.integration.test_brand_profile import profile

SCHEMA: dict[str, Any] = make_app().openapi()
SCOPED = sorted(set(operations(make_app())) - PUBLIC - SESSION_ONLY)
READS = [path for method, path in SCOPED if method == "GET"]
TABLES = [table for table in Base.metadata.sorted_tables if "workspace_id" in table.c]

# Every place outside the path where a request names an object by id, each with its own test below.
ID_FIELDS = {
    ("GET", "/v1/workspaces/{workspace_id}/audit", "cursor"),
    ("GET", "/v1/brands/{brand_id}/assets", "cursor"),
    ("GET", "/v1/brands/{brand_id}/posts", "cursor"),
    ("GET", "/v1/workspaces/{workspace_id}/brands", "cursor"),
    ("GET", "/v1/workspaces/{workspace_id}/review-queue", "brand_id"),
    ("GET", "/v1/workspaces/{workspace_id}/review-queue", "cursor"),
    ("PATCH", "/v1/posts/{post_id}", "variants.asset_id"),
    ("PATCH", "/v1/posts/{post_id}", "variants.slide_ids"),
    ("POST", "/v1/posts/{post_id}/video", "scenes.asset_id"),
    ("POST", "/v1/posts/{post_id}/video/preview", "scene.asset_id"),
    ("POST", "/v1/workspaces/{workspace_id}/posts/approve", "posts.post_id"),
}

STRATEGY = {
    "objective": "awareness",
    "cadence": {"instagram": {"per_week": 3, "auto": True, "days": [], "time": "12:00"}},
    "pillars": [{"name": "Menu hero", "angles": ["The broth"]}],
    "languages": ["en"],
    "mix": {"images": 100, "carousels": 0, "videos": 0},
    "campaign_starts_on": None,
    "campaign_ends_on": None,
}


@dataclass
class Tenant:
    """A workspace with an owner and at least one row in every workspace-owned table."""

    name: str  # in every free text of its rows, so a leak shows even without an id
    token: str
    ids: dict[str, uuid.UUID]  # by path parameter; audit_event_id is in no path

    def path(self, template: str) -> str:
        return template.format(**self.ids)


async def seed(db: AsyncSession, name: str) -> Tenant:
    at = datetime.now(UTC)

    async def add[T: Base](row: T) -> T:
        db.add(row)
        await db.flush()
        return row

    ws = (await add(Workspace(name=name))).id
    user = (await add(User(email=f"{name}@example.com".lower()))).id
    membership = (await add(Membership(workspace_id=ws, user_id=user, role=Role.owner))).id
    invite = (
        await add(
            Invite(
                workspace_id=ws,
                email=f"{name}@invited.example".lower(),
                role=Role.viewer,
                invited_by=user,
                token_hash=hash_token(f"invite-{name}"),
                expires_at=at + timedelta(days=7),
            )
        )
    ).id
    event = (
        await add(
            AuditEvent(workspace_id=ws, action="login", actor_id=user, details={"member": name})
        )
    ).id
    token = f"session-{name}"
    await add(
        UserSession(user_id=user, token_hash=hash_token(token), expires_at=at + timedelta(days=1))
    )
    api_key = (
        await add(
            ApiKey(
                workspace_id=ws,
                name=name,
                prefix="am_live_0000",
                key_hash=hash_token(f"key-{name}"),
                role=Role.viewer,
                created_by=user,
            )
        )
    ).id
    webhook = (
        await add(
            Webhook(
                workspace_id=ws,
                url=f"https://{name.lower()}.example/hook",
                events=["post.failed"],
                secret=b"blob",
            )
        )
    ).id
    job = (await add(Job(workspace_id=ws, type="noop", result={"note": name}))).id
    await add(
        UsageRecord(
            workspace_id=ws,
            job_id=job,
            provider="fake",
            model="fake",
            input_tokens=1,
            output_tokens=1,
            cost_usd=Decimal(1),
            duration_ms=1,
        )
    )
    brand = (await add(Brand(workspace_id=ws, website_url=f"https://{name.lower()}.example/"))).id
    of_brand = {"workspace_id": ws, "brand_id": brand}
    for version in (1, None):  # the current profile and a draft
        await add(BrandProfileVersion(**of_brand, version=version, fields=profile(name=name)))
    await add(Strategy(**of_brand, fields=STRATEGY, saved_at=at))
    await add(
        CrawlPage(
            **of_brand,
            job_id=job,
            position=0,
            url=f"https://{name.lower()}.example/",
            status_code=200,
            content_type="text/html",
            content=name.encode(),
        )
    )
    await add(
        PhotoRequest(
            **of_brand,
            created_by=user,
            email="owner@example.com",
            brand_name=name,
            sender_name=name,
            sender_email="sender@example.com",
            token_hash=hash_token(f"photo-{name}"),
            expires_at=at + timedelta(days=7),
        )
    )
    await add(AggregatorProfile(**of_brand, profile_key=name.encode()))
    await add(SocialAccount(**of_brand, platform="instagram", handle=name, consented_at=at))
    asset = (
        await add(
            Asset(
                **of_brand,
                variant="original",
                type="image",
                source="uploaded",
                name=name,
                ext="png",
                size_bytes=1,
            )
        )
    ).id
    video = (
        await add(
            Asset(
                **of_brand,
                variant="original",
                type="video",
                source="uploaded",
                name=name,
                ext="mp4",
                size_bytes=1,
                provider=RENDER_PROVIDER,
                model=RENDER_MODEL,
                prompt_used=json.dumps([str(asset)] * 3),
            )
        )
    ).id
    slot = (
        await add(
            CalendarSlot(
                **of_brand,
                platform="instagram",
                starts_at=at + timedelta(days=3),
                pillar="Menu hero",
                format="image",
                idea=name,
                why_now=name,
                cites_kind="season",
                cites_label="winter",
            )
        )
    ).id
    post = (await add(Post(**of_brand, slot_id=slot, status="needs_review"))).id
    of_post = {"workspace_id": ws, "post_id": post}
    variant = (
        await add(
            PostVariant(
                **of_post,
                platform="instagram",
                text=name,
                hashtags=["ramen"],
                alt_text=name,
                language="en",
                visual_source="uploaded",
                asset_id=asset,
                ai_generated=False,
                visual_reason=name,
                review_flags=[],
            )
        )
    ).id
    await add(
        PostVariant(
            **of_post,
            platform="facebook",
            text=name,
            hashtags=[],
            alt_text=name,
            language="en",
            visual_source="uploaded",
            asset_id=video,
            ai_generated=False,
            visual_reason=name,
            review_flags=[],
        )
    )
    of_variant = {**of_post, "post_variant_id": variant, "platform": "instagram"}
    await add(ReviewEvent(**of_post, actor_id=user, kind="edit", version=1, diff=[]))
    await add(
        PostAlternative(
            **of_post,
            platform="instagram",
            kind="caption",
            job_id=uuid.uuid4(),
            text=name,
            hashtags=["ramen"],
        )
    )
    await add(
        ApprovalLink(
            **of_post,
            user_id=user,
            post_version=1,
            shown={"text": name},
            total=1,
            blocked=0,
            expires_at=at + timedelta(days=3),
        )
    )
    await add(
        PublishAttempt(
            **of_variant,
            attempt_no=1,
            round=0,
            idempotency_key=f"{variant}:1",
            status="succeeded",
            remote_id=name,
            url=f"https://social.example/{name}",
            finished_at=at,
        )
    )
    await add(MetricSnapshot(**of_variant, horizon="1h", reach=100, likes=10))
    link = (
        await add(
            ShortLink(
                **of_variant,
                brand_id=brand,
                code=uuid.uuid4().hex[:11],
                url_hash=hash_token(name),
                short_url=f"https://go.example/{name}",
                target_url=f"https://{name.lower()}.example/menu",
            )
        )
    ).id
    await add(LinkClick(**of_variant, brand_id=brand, short_link_id=link, ua_class="mobile"))
    voice_post = (await add(VoicePost(**of_brand, remote_id="1", caption=f"{name} says hello"))).id
    await add(
        VoiceProfile(
            **of_brand,
            reading={
                "words": [name],
                "dos": [],
                "donts": [],
                "emoji": "rarely",
                "emojis": [],
                "hashtags": [],
                "typical_length": 10,
                "themes": [],
                "posts": 3,
            },
            learned_at=datetime.now(UTC),
        )
    )
    client_link = (
        await add(
            ClientLink(
                workspace_id=ws,
                brand_id=brand,
                created_by=user,
                name=f"{name} client",
                expires_at=datetime.now(UTC) + timedelta(days=30),
            )
        )
    ).id
    await add(
        PostComment(
            workspace_id=ws,
            post_id=post,
            client_link_id=client_link,
            author=f"{name} client",
            body=f"{name} comment",
            post_version=1,
        )
    )
    learned = {"evidence": f"{name} evidence", "posts": []}
    learning = (await add(Learning(**of_brand, text=f"{name} learning", **learned))).id
    return Tenant(
        name,
        token,
        {
            "workspace_id": ws,
            "brand_id": brand,
            "asset_id": asset,
            "calendar_slot_id": slot,
            "post_id": post,
            "job_id": job,
            "api_key_id": api_key,
            "membership_id": membership,
            "invite_id": invite,
            "audit_event_id": event,
            "webhook_id": webhook,
            "voice_post_id": voice_post,
            "client_link_id": client_link,
            "learning_id": learning,
        },
    )


@pytest.fixture
async def a(db_session: AsyncSession) -> Tenant:
    return await seed(db_session, "Alpha")


@pytest.fixture
async def b(db_session: AsyncSession) -> Tenant:
    return await seed(db_session, "Bravo")


async def rows(db: AsyncSession, tenant: Tenant) -> dict[str, list[Any]]:
    """Every row the workspace owns, and the workspace itself, as stored."""
    ws = tenant.ids["workspace_id"]
    found = {}
    for table in [*TABLES, Base.metadata.tables["workspaces"]]:
        owner = table.c.id if table.name == "workspaces" else table.c.workspace_id
        result = await db.execute(select(table).where(owner == ws).order_by(table.c.id))
        found[table.name] = [tuple(r) for r in result]
    return found


def assert_no_trace(response: Response, tenant: Tenant) -> None:
    text = response.text.lower()
    assert tenant.name.lower() not in text
    assert not [name for name, value in tenant.ids.items() if str(value) in text]


def id_fields(schema: dict[str, Any], prefix: str = "") -> Iterator[str]:
    """The dotted names of the uuid fields in a request schema."""
    if "$ref" in schema:
        yield from id_fields(SCHEMA["components"]["schemas"][schema["$ref"].split("/")[-1]], prefix)
    if schema.get("format") == "uuid":
        yield prefix
    for name, field in schema.get("properties", {}).items():
        yield from id_fields(field, f"{prefix}.{name}".lstrip("."))
    for part in (*schema.get("anyOf", ()), *schema.get("allOf", ()), *schema.get("oneOf", ())):
        yield from id_fields(part, prefix)
    if "items" in schema:
        yield from id_fields(schema["items"], prefix)


class TestNFR_S5:
    async def test_nfr_s5_the_sweep_covers_every_workspace_owned_table(
        self, db_session: AsyncSession, b: Tenant
    ) -> None:
        stored = await rows(db_session, b)
        empty = [name for name, found in stored.items() if not found]
        assert not empty, f"seed() makes no row in {empty}: add one, so the sweep covers it"

    def test_nfr_s5_the_sweep_covers_every_id_a_request_can_name(self) -> None:
        found = set()
        for method, path in SCOPED:
            operation = SCHEMA["paths"][path][method.lower()]
            for parameter in operation.get("parameters", []):
                if parameter["in"] == "query":
                    names = id_fields(parameter["schema"], parameter["name"])
                    found |= {(method, path, name) for name in names}
            for content in operation.get("requestBody", {}).get("content", {}).values():
                found |= {(method, path, name) for name in id_fields(content["schema"])}
        assert found == ID_FIELDS, "test the new id field with another workspace's id, then list it"

    @pytest.mark.parametrize(("method", "path"), SCOPED)
    async def test_nfr_s5_another_workspaces_owner_is_refused_on_every_route(
        self,
        method: str,
        path: str,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        a: Tenant,
        b: Tenant,
    ) -> None:
        before = await rows(db_session, b)
        response = await auth_client.request(
            method,
            b.path(path),  # a KeyError here: seed() needs a row for the new path parameter
            headers=as_(a.token),
            json={} if method in MUTATING else None,
        )
        (parameter,) = re.findall(r"{(\w+)_id}", path)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == f"{parameter}_not_found"
        assert_no_trace(response, b)
        assert await rows(db_session, b) == before

    async def test_nfr_s5_another_workspaces_data_changes_no_answer(
        self, auth_client: AsyncClient, db_session: AsyncSession, a: Tenant
    ) -> None:
        """Lists, counts and sums: what A reads is the same before and after B exists."""

        async def read() -> dict[str, str]:
            answers = {}
            for path in [*READS, "/v1/me"]:
                response = await auth_client.get(a.path(path), headers=as_(a.token))
                assert response.status_code == 200, (path, response.text)
                # Signed media URLs differ by their expiry.
                answers[path] = re.sub(
                    r"\?expires=[^\"]*|\"expires_at\":\"[^\"]*", "", response.text
                )
            return answers

        alone = await read()
        await seed(db_session, "Bravo")
        assert await read() == alone


class TestNFR_S5_IdsInRequests:
    """A's own route, naming one of B's objects in the query or the body."""

    @pytest.mark.parametrize(
        ("path", "of"),
        [
            ("/v1/brands/{brand_id}/assets", "asset_id"),
            ("/v1/brands/{brand_id}/posts", "post_id"),
            ("/v1/workspaces/{workspace_id}/audit", "audit_event_id"),
            ("/v1/workspaces/{workspace_id}/brands", "brand_id"),
            ("/v1/workspaces/{workspace_id}/review-queue", "post_id"),
        ],
    )
    async def test_nfr_s5_a_cursor_of_another_workspace_shows_none_of_it(
        self, path: str, of: str, auth_client: AsyncClient, a: Tenant, b: Tenant
    ) -> None:
        response = await auth_client.get(
            a.path(path), params={"cursor": str(b.ids[of])}, headers=as_(a.token)
        )
        assert response.status_code == (422 if path.endswith("review-queue") else 200)
        assert_no_trace(response, b)

    async def test_nfr_s5_the_review_queue_of_another_workspaces_brand_is_empty(
        self, auth_client: AsyncClient, a: Tenant, b: Tenant
    ) -> None:
        response = await auth_client.get(
            a.path("/v1/workspaces/{workspace_id}/review-queue"),
            params={"brand_id": str(b.ids["brand_id"])},
            headers=as_(a.token),
        )
        assert (response.status_code, response.json()["items"]) == (200, [])
        assert_no_trace(response, b)

    @pytest.mark.parametrize("field", ["asset_id", "slide_ids"])
    async def test_nfr_s5_another_workspaces_photo_cannot_go_on_a_post(
        self, auth_client: AsyncClient, db_session: AsyncSession, a: Tenant, b: Tenant, field: str
    ) -> None:
        mine, theirs = await rows(db_session, a), await rows(db_session, b)
        theirs_id = str(b.ids["asset_id"])
        change: dict[str, Any] = {"platform": "instagram"}
        change[field] = theirs_id if field == "asset_id" else [theirs_id]
        response = await auth_client.patch(
            a.path("/v1/posts/{post_id}"),
            json={"base_version": 1, "variants": [change]},
            headers=as_(a.token),
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "asset_not_usable"
        assert_no_trace(response, b)
        assert await rows(db_session, a) == mine
        assert await rows(db_session, b) == theirs

    async def test_nfr_s5_another_workspaces_photo_cannot_go_in_a_video(
        self, auth_client: AsyncClient, a: Tenant, b: Tenant
    ) -> None:
        ours, theirs = ({"asset_id": str(t.ids["asset_id"])} for t in (a, b))
        path = a.path("/v1/posts/{post_id}/video")
        body = {"base_version": 1, "template": "clean", "scenes": [ours, ours, theirs]}
        for url, sent in (
            (path, body),
            (f"{path}/preview", {"template": "clean", "scene": theirs}),
        ):
            r = await auth_client.post(url, json=sent, headers=as_(a.token))
            assert (r.status_code, r.json()["error"]["code"]) == (422, "asset_not_usable")
            assert_no_trace(r, b)

    async def test_nfr_s5_bulk_approve_leaves_another_workspaces_post_alone(
        self, auth_client: AsyncClient, db_session: AsyncSession, a: Tenant, b: Tenant
    ) -> None:
        before = await rows(db_session, b)
        mine, theirs, unknown = str(a.ids["post_id"]), str(b.ids["post_id"]), str(uuid.uuid4())
        response = await auth_client.post(
            a.path("/v1/workspaces/{workspace_id}/posts/approve"),
            json={"posts": [{"post_id": p, "base_version": 1} for p in (mine, theirs, unknown)]},
            headers=as_(a.token),
        )
        assert response.status_code == 200
        assert response.json()["approved"] == [mine]
        foreign, missing = response.json()["skipped"]
        assert foreign == {**missing, "post_id": theirs}  # the same answer as an unknown id
        assert foreign["code"] == "post_not_found"
        assert await rows(db_session, b) == before
