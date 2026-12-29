"""Brand list API (FR-M1): GET /v1/workspaces/{workspace_id}/brands, a keyset page of the
workspace's brands with the card data the /brands page and the shell switcher show."""

import importlib
import io
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession
from uuid_utils.compat import uuid7

from app.core.security import hash_token
from tests.helpers import SignIn, accounts, as_, client_for, make_app
from tests.integration.test_brand_profile import profile

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


def mod(name: str) -> Any:
    return importlib.import_module(f"app.domain.{name}")


@pytest.fixture
async def api(db_session: AsyncSession, tmp_path: Path) -> AsyncIterator[AsyncClient]:
    app = make_app(storage_local_root=tmp_path)

    async def override() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
    async with client_for(app) as c:
        c.base_url = httpx.URL("https://test")
        yield c


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    # raising=False: before the build `now` does not exist yet, and the tests fail on the route.
    monkeypatch.setattr("app.services.brands.now", lambda: NOW, raising=False)


def ids(n: int) -> list[uuid.UUID]:
    """n fresh UUIDv7s in ascending order (two made in one millisecond are not ordered)."""
    return sorted(uuid.UUID(str(uuid7())) for _ in range(n))


async def add_brand(
    db: AsyncSession,
    ws_id: uuid.UUID,
    brand_id: uuid.UUID | None = None,
    url: str | None = "https://example.com/",
    tz: str = "UTC",
) -> uuid.UUID:
    brand = mod("brands").Brand(workspace_id=ws_id, website_url=url, timezone=tz)
    if brand_id is not None:
        brand.id = brand_id
    db.add(brand)
    await db.flush()
    return uuid.UUID(str(brand.id))


async def add_version(
    db: AsyncSession,
    ws_id: uuid.UUID,
    brand_id: uuid.UUID,
    version: int | None,
    **changes: Any,
) -> None:
    db.add(
        mod("brands").BrandProfileVersion(
            workspace_id=ws_id,
            brand_id=brand_id,
            version=version,
            fields=profile(**changes),
            edited=[],
        )
    )
    await db.flush()


async def add_slot(
    db: AsyncSession,
    ws_id: uuid.UUID,
    brand_id: uuid.UUID,
    starts_at: datetime,
    platform: str = "instagram",
) -> uuid.UUID:
    slot = mod("calendar").CalendarSlot(
        workspace_id=ws_id,
        brand_id=brand_id,
        platform=platform,
        starts_at=starts_at,
        pillar="Menu hero",
        format="image",
        idea="Tonkotsu, 18 hours in the pot",
        why_now="First cold week",
        cites_kind="season",
        cites_label="winter",
    )
    db.add(slot)
    await db.flush()
    return uuid.UUID(str(slot.id))


async def add_post(
    db: AsyncSession,
    ws_id: uuid.UUID,
    brand_id: uuid.UUID,
    slot_id: uuid.UUID,
    status: str = "needs_review",
) -> None:
    db.add(mod("posts").Post(workspace_id=ws_id, brand_id=brand_id, slot_id=slot_id, status=status))
    await db.flush()


async def add_account(
    db: AsyncSession,
    ws_id: uuid.UUID,
    brand_id: uuid.UUID,
    platform: str,
    *,
    disconnected: bool = False,
) -> None:
    db.add(
        mod("social_accounts").SocialAccount(
            workspace_id=ws_id,
            brand_id=brand_id,
            platform=platform,
            consented_at=NOW,
            disconnected_at=NOW if disconnected else None,
        )
    )
    await db.flush()


async def add_asset(
    db: AsyncSession,
    ws_id: uuid.UUID,
    brand_id: uuid.UUID,
    asset_id: uuid.UUID | None = None,
    *,
    source: str = "uploaded",
    type: str = "image",  # noqa: A002
    parent_id: uuid.UUID | None = None,
    variant: str | None = None,
    deleted: bool = False,
    age: int = 0,
) -> uuid.UUID:
    """A stored-file row without bytes. A larger `age` is an older asset."""
    extra: dict[str, Any] = {}
    if source == "crawled":
        extra["rights_confirmed_at"] = NOW
    if source == "generated":
        extra.update(prompt_used="p", provider="fake", model="fake")
    asset = mod("assets").Asset(
        workspace_id=ws_id,
        brand_id=brand_id,
        parent_id=parent_id,
        variant=variant or ("original" if parent_id is None else "thumbnail"),
        type=type,
        source=source,
        name="a",
        ext="jpg",
        size_bytes=10,
        width=16,
        height=16,
        deleted_at=NOW if deleted else None,
        created_at=NOW - timedelta(minutes=age),
        **extra,
    )
    # Ids are time-ordered, as the app makes them, and the covers go by id.
    asset.id = asset_id or uuid7(
        nanoseconds=int((NOW - timedelta(minutes=age)).timestamp()) * 10**9
    )
    db.add(asset)
    await db.flush()
    return uuid.UUID(str(asset.id))


async def listing(
    api: AsyncClient, token: str, ws_id: uuid.UUID, query: str = ""
) -> httpx.Response:
    return await api.get(f"/v1/workspaces/{ws_id}/brands{query}", headers=as_(token))


async def items_of(api: AsyncClient, token: str, ws_id: uuid.UUID) -> list[dict[str, Any]]:
    r = await listing(api, token, ws_id)
    assert r.status_code == 200, r.text
    items: list[dict[str, Any]] = r.json()["items"]
    return items


def jpeg(w: int = 400, h: int = 400) -> bytes:
    buf = io.BytesIO()
    Image.effect_noise((w, h), 60).convert("RGB").save(buf, "JPEG")
    return buf.getvalue()


class TestFR_M1:
    async def test_fr_m1_1_pages_by_id_with_next_cursor(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        first, second, third = ids(3)
        for brand_id in (third, first, second):
            await add_brand(db_session, workspace.id, brand_id)
        token = await sign_in("editor")

        r = await listing(api, token, workspace.id, "?limit=2")
        assert r.status_code == 200
        body = r.json()
        assert set(body) == {"items", "next_cursor"}
        assert [i["id"] for i in body["items"]] == [str(first), str(second)]
        assert body["next_cursor"] == str(second)

        r = await listing(api, token, workspace.id, f"?limit=2&cursor={second}")
        assert [i["id"] for i in r.json()["items"]] == [str(third)]
        assert r.json()["next_cursor"] is None

        r = await listing(api, token, workspace.id, "?limit=2&cursor=")
        assert [i["id"] for i in r.json()["items"]] == [str(first), str(second)]

    async def test_fr_m1_1_next_cursor_is_null_when_the_page_holds_every_brand(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        await add_brand(db_session, workspace.id)
        await add_brand(db_session, workspace.id)
        r = await listing(api, await sign_in("editor"), workspace.id, "?limit=2")
        assert len(r.json()["items"]) == 2
        assert r.json()["next_cursor"] is None

    async def test_fr_m1_2_a_brand_of_another_workspace_is_not_listed(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        other = accounts().Workspace(name="Other Kitchen")
        db_session.add(other)
        await db_session.flush()
        mine = await add_brand(db_session, workspace.id)
        theirs = await add_brand(db_session, other.id)
        await add_version(db_session, other.id, theirs, 1, name="Theirs")
        await add_slot(db_session, other.id, theirs, NOW + HOUR)
        items = await items_of(api, await sign_in("editor"), workspace.id)
        assert [i["id"] for i in items] == [str(mine)]

    async def test_fr_m1_3_profile_fields_come_from_the_current_version(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id, no_colours = ids(2)
        await add_brand(db_session, workspace.id, brand_id, "https://nori.example/", "Asia/Tokyo")
        await add_version(
            db_session,
            workspace.id,
            brand_id,
            1,
            name="Old name",
            industry={"vertical": "cafe", "speciality": "x"},
            colours=["#000000"],
        )
        await add_version(
            db_session,
            workspace.id,
            brand_id,
            2,
            name="Nori Kitchen",
            industry={"vertical": "restaurant", "speciality": "Hand rolls"},
            colours=["#AA0000", "#00BB00"],
        )
        await add_version(
            db_session,
            workspace.id,
            brand_id,
            None,
            name="Draft name",
            industry={"vertical": "retail", "speciality": "x"},
            colours=["#0000CC"],
        )
        await add_brand(db_session, workspace.id, no_colours)
        await add_version(db_session, workspace.id, no_colours, 1, colours=[])

        by_id = {i["id"]: i for i in await items_of(api, await sign_in("viewer"), workspace.id)}
        item = by_id[str(brand_id)]
        assert item["name"] == "Nori Kitchen"
        assert item["vertical"] == "restaurant"
        assert item["colour"].lower() == "#aa0000"
        assert item["timezone"] == "Asia/Tokyo"
        assert item["website_url"] == "https://nori.example/"
        assert by_id[str(no_colours)]["colour"] is None

    async def test_fr_m1_4_brands_without_a_numbered_profile_are_listed(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        bare, draft_only, manual = ids(3)
        await add_brand(db_session, workspace.id, bare, "https://bare.example/")
        await add_brand(db_session, workspace.id, draft_only, "https://draft.example/")
        await add_version(db_session, workspace.id, draft_only, None, name="Draft")
        await add_brand(db_session, workspace.id, manual, None)

        items = await items_of(api, await sign_in("editor"), workspace.id)
        assert [i["id"] for i in items] == [str(bare), str(draft_only), str(manual)]
        for item in items:
            assert (item["name"], item["vertical"], item["colour"]) == (None, None, None)
        assert [i["website_url"] for i in items] == [
            "https://bare.example/",
            "https://draft.example/",
            None,
        ]

    async def test_fr_m1_5_next_post_is_the_earliest_future_slot(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id = await add_brand(db_session, workspace.id)
        await add_slot(db_session, workspace.id, brand_id, NOW - HOUR, "facebook")
        await add_slot(db_session, workspace.id, brand_id, NOW + 2 * HOUR, "gbp")
        soon = await add_slot(db_session, workspace.id, brand_id, NOW + HOUR, "instagram")
        token = await sign_in("editor")

        (item,) = await items_of(api, token, workspace.id)
        assert set(item["next_post"]) == {"starts_at", "platform"}
        assert item["next_post"]["platform"] == "instagram"
        assert datetime.fromisoformat(item["next_post"]["starts_at"]) == NOW + HOUR

        await add_post(db_session, workspace.id, brand_id, soon, "skipped")
        (item,) = await items_of(api, token, workspace.id)
        assert item["next_post"]["platform"] == "gbp"
        assert datetime.fromisoformat(item["next_post"]["starts_at"]) == NOW + 2 * HOUR

    async def test_fr_m1_5_next_post_is_null_with_only_past_slots(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id = await add_brand(db_session, workspace.id)
        await add_slot(db_session, workspace.id, brand_id, NOW - HOUR)
        await add_slot(db_session, workspace.id, brand_id, NOW - 5 * HOUR)
        (item,) = await items_of(api, await sign_in("editor"), workspace.id)
        assert item["next_post"] is None

    async def test_fr_m1_6_needs_review_counts_only_needs_review_posts(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id, quiet = ids(2)
        await add_brand(db_session, workspace.id, brand_id)
        await add_brand(db_session, workspace.id, quiet)
        for status in ("needs_review", "needs_review", "approved", "rejected"):
            slot = await add_slot(db_session, workspace.id, brand_id, NOW + HOUR)
            await add_post(db_session, workspace.id, brand_id, slot, status)
        items = await items_of(api, await sign_in("editor"), workspace.id)
        assert [i["needs_review"] for i in items] == [2, 0]

    async def test_fr_m1_7_accounts_are_the_connected_platforms_once_in_order(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id, none = ids(2)
        await add_brand(db_session, workspace.id, brand_id)
        await add_brand(db_session, workspace.id, none)
        await add_account(db_session, workspace.id, brand_id, "gbp")
        await add_account(db_session, workspace.id, brand_id, "instagram")
        # A reconnect adds a row: the old one is disconnected, the new one connected.
        await add_account(db_session, workspace.id, brand_id, "facebook", disconnected=True)
        await add_account(db_session, workspace.id, brand_id, "facebook", disconnected=True)
        await add_account(db_session, workspace.id, brand_id, "instagram", disconnected=True)
        items = await items_of(api, await sign_in("editor"), workspace.id)
        assert items[0]["accounts"] == ["instagram", "gbp"]
        assert items[1]["accounts"] == []

    async def test_fr_m1_8_covers_are_at_most_five_signed_urls_newest_first(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id = await add_brand(db_session, workspace.id)
        ws = workspace.id
        # Older assets get smaller ids and an earlier time, so every "newest" rule agrees.
        photo_ids = ids(7)
        for age, photo_id in zip(range(7, 0, -1), photo_ids, strict=True):
            source = "crawled" if age % 2 else "uploaded"
            await add_asset(db_session, ws, brand_id, photo_id, source=source, age=age)
        newest_first = [str(i) for i in reversed(photo_ids)][:5]
        await add_asset(db_session, ws, brand_id, deleted=True)
        await add_asset(db_session, ws, brand_id, source="generated")
        await add_asset(db_session, ws, brand_id, type="logo")
        await add_asset(db_session, ws, brand_id, type="video")
        await add_asset(db_session, ws, brand_id, parent_id=photo_ids[-1], variant="1:1")
        extra = await add_asset(db_session, ws, brand_id, deleted=True)
        await add_asset(db_session, ws, brand_id, parent_id=extra, variant="thumbnail")

        (item,) = await items_of(api, await sign_in("editor"), workspace.id)
        covers = item["covers"]
        assert len(covers) == 5
        for url, asset_id in zip(covers, newest_first, strict=True):
            assert f"/{asset_id}." in url
            assert "sig=" in url
            assert f"/brand/{brand_id}/" in url

    async def test_fr_m1_8_a_live_thumbnail_is_the_cover_else_the_original(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id = await add_brand(db_session, workspace.id)
        ws = workspace.id
        with_thumb = await add_asset(db_session, ws, brand_id, age=1)
        thumb = await add_asset(db_session, ws, brand_id, parent_id=with_thumb)
        without = await add_asset(db_session, ws, brand_id, age=2)
        await add_asset(db_session, ws, brand_id, parent_id=without, deleted=True)

        (item,) = await items_of(api, await sign_in("editor"), workspace.id)
        first, second = item["covers"]
        assert str(thumb) in first
        assert str(with_thumb) not in first
        assert str(without) in second

    async def test_fr_m1_8_cover_urls_serve_the_assets_bytes(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id = await add_brand(db_session, workspace.id)
        token = await sign_in("editor")
        made: list[dict[str, Any]] = []
        for name in ("one.jpg", "two.jpg"):
            r = await api.post(
                f"/v1/brands/{brand_id}/assets",
                files={"file": (name, jpeg(), "image/jpeg")},
                data={"logo": "false"},
                headers=as_(token),
            )
            assert r.status_code == 201, r.text
            made.append(r.json())
        # The older upload loses its thumbnail, so its cover is the original.
        thumbs = {d["variant"]: d["id"] for d in made[0]["derived"]}
        await db_session.execute(
            text("UPDATE assets SET deleted_at = now() WHERE id = :i"), {"i": thumbs["thumbnail"]}
        )
        live = {d["variant"]: d["id"] for d in made[1]["derived"]}

        items = await items_of(api, token, workspace.id)
        urls: list[str] = items[0]["covers"]
        assert len(urls) == 2
        wanted = {made[0]["id"]: made[0]["id"], made[1]["id"]: live["thumbnail"]}
        paths = [httpx.URL(u).raw_path.decode() for u in urls]
        for expected in wanted.values():
            assert sum(expected in p for p in paths) == 1
        for path in paths:
            got = await api.get(path)
            assert got.status_code == 200
            assert got.headers["content-type"].startswith("image/jpeg")
            assert got.content.startswith(b"\xff\xd8")

    async def test_fr_m1_9_a_non_member_gets_404_workspace_not_found(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        await add_brand(db_session, workspace.id)
        r = await listing(api, await sign_in(None), workspace.id)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "workspace_not_found"
        r = await listing(api, await sign_in("viewer"), uuid.uuid4())
        assert (r.status_code, r.json()["error"]["code"]) == (404, "workspace_not_found")

    async def test_fr_m1_9_a_viewer_reads_the_list(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        await add_brand(db_session, workspace.id)
        r = await listing(api, await sign_in("viewer"), workspace.id)
        assert r.status_code == 200
        assert len(r.json()["items"]) == 1

    @pytest.mark.parametrize(
        "query", ["?limit=0", "?limit=101", "?cursor=not-a-uuid", "?limit=abc"]
    )
    async def test_fr_m1_9_bad_limit_or_cursor_gets_422(
        self, query: str, api: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        r = await listing(api, await sign_in("viewer"), workspace.id, query)
        assert r.status_code == 422

    async def test_fr_m1_9_limit_100_is_accepted(
        self, api: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        r = await listing(api, await sign_in("viewer"), workspace.id, "?limit=100")
        assert r.status_code == 200
        assert r.json() == {"items": [], "next_cursor": None}

    async def test_fr_m1_10_same_statement_count_for_one_and_five_brands(
        self, api: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        token = await sign_in("editor")
        one = workspace
        five = accounts().Workspace(name="Five Kitchens")
        db_session.add(five)
        await db_session.flush()
        user_id = await db_session.scalar(
            text("SELECT user_id FROM sessions WHERE token_hash = :h"), {"h": hash_token(token)}
        )
        db_session.add(
            accounts().Membership(
                workspace_id=five.id, user_id=user_id, role=accounts().Role.editor
            )
        )
        await db_session.flush()

        for ws, n in ((one, 1), (five, 5)):
            for _ in range(n):
                brand_id = await add_brand(db_session, ws.id)
                await add_version(db_session, ws.id, brand_id, 1)
                slot = await add_slot(db_session, ws.id, brand_id, NOW + HOUR)
                await add_post(db_session, ws.id, brand_id, slot)
                await add_account(db_session, ws.id, brand_id, "instagram")
                photo = await add_asset(db_session, ws.id, brand_id)
                await add_asset(db_session, ws.id, brand_id, parent_id=photo)
        await db_session.flush()

        engine = db_session.bind.sync_engine  # type: ignore[union-attr]
        counts: list[int] = []
        for ws, n in ((one, 1), (five, 5)):
            seen: list[str] = []

            def record(
                conn: Any,
                cursor: Any,
                statement: str,
                parameters: Any,
                context: Any,
                executemany: Any,
                seen: list[str] = seen,
            ) -> None:
                seen.append(statement)

            listener: Callable[..., None] = record
            event.listen(engine, "before_cursor_execute", listener)
            try:
                items = await items_of(api, token, ws.id)
            finally:
                event.remove(engine, "before_cursor_execute", listener)
            assert len(items) == n
            assert items[0]["covers"] and items[0]["accounts"] and items[0]["next_post"]
            assert items[0]["needs_review"] == 1
            counts.append(len(seen))
        assert counts[0] == counts[1]
