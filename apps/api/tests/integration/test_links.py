"""Short links (FR-I7): the /l/{code} redirect, the click log with bot and rate filtering, and the
two click reads. Every test runs on `db_session` (rate_limit.hit's commit rolls back with it), with
its own client IP through ASGITransport(client=(ip, 123))."""

import hashlib
import importlib
import secrets
import uuid
from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from tests.helpers import SignIn, accounts, as_, make_app

ORIGIN = "http://localhost:5110"
ANDROID = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Mobile Safari/537.36"
)
INSTAGRAM_APP = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like "
    "Gecko) Mobile/15E148 Instagram 309.0.0.40.113 (iPhone14,2; iOS 17_0; en_US)"
)
FACEBOOK_APP = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like "
    "Gecko) Mobile/15E148 [FBAN/FBIOS;FBAV/440.0.0.30.110;FBBV/123;FBDV/iPhone14,2;FBMD/iPhone;"
    "FBSN/iOS;FBSV/17.0;FBLC/en_US]"
)
IPHONE_SAFARI = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like "
    "Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
WINDOWS_CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
NO_UA: Any = None
BOTS = [
    "curl/8.4.0",
    "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    "WhatsApp/2.23.20.0 A",
    "LinkedInBot/1.0",
    "python-requests/2.31.0",
    "   ",
    NO_UA,
]
LINK_CLICK_COLUMNS = {
    "id",
    "workspace_id",
    "created_at",
    "updated_at",
    "short_link_id",
    "brand_id",
    "post_id",
    "post_variant_id",
    "platform",
    "ua_class",
    "referrer_host",
}
SHORT_LINK_COLUMNS = {
    "id",
    "workspace_id",
    "created_at",
    "updated_at",
    "brand_id",
    "post_id",
    "post_variant_id",
    "platform",
    "code",
    "url_hash",
    "short_url",
    "target_url",
}
IN_WINDOW = datetime(2026, 2, 20, 12, tzinfo=UTC)  # inside the default window of NOW below
NOW = datetime(2026, 3, 1, 23, 30, tzinfo=UTC)  # 2026-03-02 12:30 in Pacific/Auckland


def mod(name: str) -> Any:
    return importlib.import_module(name)


def calendar() -> Any:
    return mod("app.services.strategy.calendar")


@dataclass
class Seeded:
    brand_id: uuid.UUID
    post_id: uuid.UUID
    variants: dict[str, uuid.UUID] = field(default_factory=dict)
    links: dict[str, Any] = field(default_factory=dict)  # platform -> ShortLink row


async def add_brand(db: AsyncSession, workspace_id: uuid.UUID, tz: str = "UTC") -> uuid.UUID:
    brand = mod("app.domain.brands").Brand(workspace_id=workspace_id, website_url=None, timezone=tz)
    db.add(brand)
    await db.flush()
    return uuid.UUID(str(brand.id))


async def add_post(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    *,
    platforms: Sequence[str] = ("facebook",),
    linked: Sequence[str] = ("facebook",),
) -> Seeded:
    """A published post with one variant per platform and one ShortLink per `linked` platform."""
    cal, posts, links = mod("app.domain.calendar"), mod("app.domain.posts"), mod("app.domain.links")
    slot = cal.CalendarSlot(
        workspace_id=workspace_id,
        brand_id=brand_id,
        platform=platforms[0],
        starts_at=datetime(2026, 3, 1, 10, tzinfo=UTC),
        pillar="Menu hero",
        format="image",
        idea="Tonkotsu, 18 hours in the pot",
        why_now="First cold week",
        cites_kind="season",
        cites_label="winter",
    )
    db.add(slot)
    await db.flush()
    post = posts.Post(
        workspace_id=workspace_id, brand_id=brand_id, slot_id=slot.id, status="published"
    )
    db.add(post)
    await db.flush()
    seeded = Seeded(brand_id, uuid.UUID(str(post.id)))
    for platform in platforms:
        v = posts.PostVariant(
            workspace_id=workspace_id,
            post_id=post.id,
            platform=platform,
            text="Tonkotsu ramen: 18 hours in the pot.",
            hashtags=["ramen"],
            alt_text="A bowl of tonkotsu ramen",
            first_comment=None,
            link="https://ex.com/a" if platform in linked else None,
            language="en",
            visual_source="none",
            asset_id=None,
            ai_generated=False,
            visual_reason="None",
            review_flags=[],
        )
        db.add(v)
        await db.flush()
        seeded.variants[platform] = uuid.UUID(str(v.id))
    for platform in linked:
        code = secrets.token_urlsafe(8)
        row = links.ShortLink(
            workspace_id=workspace_id,
            brand_id=brand_id,
            post_id=post.id,
            post_variant_id=seeded.variants[platform],
            platform=platform,
            code=code,
            url_hash=hashlib.sha256(b"https://ex.com/a").hexdigest(),
            short_url=f"{ORIGIN}/l/{code}",
            target_url=(
                f"https://ex.com/a?utm_source={platform}&utm_medium=social"
                f"&utm_campaign=brand-202603&utm_content={post.id}"
            ),
        )
        db.add(row)
        await db.flush()
        seeded.links[platform] = row
    return seeded


async def seed(db: AsyncSession, workspace_id: uuid.UUID, **kwargs: Any) -> Seeded:
    return await add_post(db, workspace_id, await add_brand(db, workspace_id), **kwargs)


async def add_clicks(
    db: AsyncSession, link: Any, n: int, at: datetime = IN_WINDOW, ua_class: str = "mobile"
) -> None:
    model = mod("app.domain.links").LinkClick
    for _ in range(n):
        db.add(
            model(
                workspace_id=link.workspace_id,
                short_link_id=link.id,
                brand_id=link.brand_id,
                post_id=link.post_id,
                post_variant_id=link.post_variant_id,
                platform=link.platform,
                ua_class=ua_class,
                referrer_host=None,
                created_at=at,
            )
        )
    await db.flush()


async def rows(db: AsyncSession, statement: str, **params: Any) -> list[dict[str, Any]]:
    result = await db.execute(text(statement), params)
    return [dict(r._mapping) for r in result]


async def clicks_of(db: AsyncSession, link: Any) -> list[dict[str, Any]]:
    return await rows(
        db, "SELECT * FROM link_clicks WHERE short_link_id = :i ORDER BY created_at, id", i=link.id
    )


async def limit_keys(db: AsyncSession, prefix: str = "link_") -> list[str]:
    found = await rows(db, "SELECT key FROM rate_limits WHERE starts_with(key, :p)", p=prefix)
    return sorted(r["key"] for r in found)


def leaks(logs: Sequence[Mapping[str, Any]], *needles: str) -> list[str]:
    return [n for n in needles if any(n in repr(entry) for entry in logs)]


@pytest.fixture(autouse=True)
def default_origin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    get_settings = mod("app.core.settings").get_settings
    monkeypatch.delenv("APP_LINK_DOMAIN", raising=False)
    monkeypatch.setenv("PUBLIC_API_URL", ORIGIN)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def app(db_session: AsyncSession) -> FastAPI:
    """The auth_client pattern: get_db yields db_session."""
    application = make_app()

    async def override() -> AsyncIterator[AsyncSession]:
        yield db_session

    application.dependency_overrides[mod("app.db.session").get_db] = override
    return application


def visitor(app: FastAPI, ip: str) -> httpx.AsyncClient:
    """A client from `ip` that sends no User-Agent unless a request sets one."""
    c = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 123)), base_url="http://test"
    )
    del c.headers["User-Agent"]
    return c


def reader(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("198.51.100.250", 123)),
        base_url="https://test",
    )


async def click(
    c: httpx.AsyncClient, path: str, ua: str | None = ANDROID, referer: str | None = None
) -> httpx.Response:
    headers = {} if ua is None else {"User-Agent": ua}
    if referer is not None:
        headers["Referer"] = referer
    return await c.get(path, headers=headers)


def error_code(r: httpx.Response) -> str:
    code: str = r.json()["error"]["code"]
    return code


async def other_workspace(db: AsyncSession) -> uuid.UUID:
    ws = accounts().Workspace(name="Other Kitchen")
    db.add(ws)
    await db.flush()
    return uuid.UUID(str(ws.id))


class TestFR_I7:
    # AC 7: a logged click
    async def test_fr_i7_7_a_click_redirects_and_is_logged(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        async with visitor(app, "198.51.100.7") as c:
            r = await click(c, f"/l/{link.code}", ANDROID, "https://l.instagram.com/?u=secret")
        assert r.status_code == 302, r.text
        assert r.headers["location"] == link.target_url
        assert r.headers["cache-control"] == "no-store"
        [row] = await clicks_of(db_session, link)
        assert row["workspace_id"] == workspace.id
        assert (row["brand_id"], row["post_id"]) == (s.brand_id, s.post_id)
        assert (row["post_variant_id"], row["platform"]) == (s.variants["facebook"], "facebook")
        assert (row["ua_class"], row["referrer_host"]) == ("mobile", "l.instagram.com")

    @pytest.mark.parametrize(
        ("referer", "want"),
        [
            ("http://[x", None),
            ("android-app://com.instagram", None),
            ("https://u:p@l.instagram.com:443/x", "l.instagram.com"),
            ("https://LM.Facebook.com/l.php?u=secret", "lm.facebook.com"),
            ("ftp://l.instagram.com/x", None),
            ("not a url", None),
            (None, None),
        ],
    )
    async def test_fr_i7_7_referrer_host(
        self,
        referer: str | None,
        want: str | None,
        app: FastAPI,
        db_session: AsyncSession,
        workspace: Any,
    ) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        async with visitor(app, "198.51.100.8") as c:
            r = await click(c, f"/l/{link.code}", ANDROID, referer)
        assert r.status_code == 302, r.text
        [row] = await clicks_of(db_session, link)
        assert row["referrer_host"] == want

    # AC 8: classification
    @pytest.mark.parametrize("ua", BOTS)
    async def test_fr_i7_8_bots_redirect_and_log_nothing(
        self, ua: str | None, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        before = await limit_keys(db_session)
        async with visitor(app, "198.51.100.9") as c:
            r = await click(c, f"/l/{link.code}", ua)
        assert r.status_code == 302, r.text
        assert r.headers["location"] == link.target_url
        assert len(await clicks_of(db_session, link)) == 0
        assert await limit_keys(db_session) == before  # no counter is hit for a bot

    @pytest.mark.parametrize(
        ("ua", "want"),
        [
            (INSTAGRAM_APP, "in_app"),
            (FACEBOOK_APP, "in_app"),
            (IPHONE_SAFARI, "mobile"),
            (ANDROID, "mobile"),
            (WINDOWS_CHROME, "desktop"),
            ("Mozilla/5.0 (X11; CrOS x86_64 14541.0.0)", "desktop"),
            ("SomeReader/1.0", "other"),
        ],
    )
    async def test_fr_i7_8_people_are_classified(
        self, ua: str, want: str, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        async with visitor(app, "198.51.100.10") as c:
            r = await click(c, f"/l/{link.code}", ua)
        assert r.status_code == 302, r.text
        [row] = await clicks_of(db_session, link)
        assert row["ua_class"] == want

    # AC 9: burst and IP cap
    async def test_fr_i7_9_a_burst_logs_ten_and_another_ua_still_logs(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        async with visitor(app, "198.51.100.11") as c:
            answers = [(await click(c, f"/l/{link.code}", ANDROID)).status_code for _ in range(12)]
            assert answers == [302] * 12
            assert len(await clicks_of(db_session, link)) == 10
            assert (await click(c, f"/l/{link.code}", WINDOWS_CHROME)).status_code == 302
        assert len(await clicks_of(db_session, link)) == 11

    async def test_fr_i7_9_one_ip_logs_at_most_sixty(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        async with visitor(app, "198.51.100.12") as c:
            for i in range(70):
                ua = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Reader/{i}"
                assert (await click(c, f"/l/{link.code}", ua)).status_code == 302
        assert len(await clicks_of(db_session, link)) == 60
        async with visitor(app, "198.51.100.13") as c:  # another IP is not capped
            assert (await click(c, f"/l/{link.code}", WINDOWS_CHROME)).status_code == 302
        assert len(await clicks_of(db_session, link)) == 61

    # AC 10: misses and open redirect
    async def test_fr_i7_10_misses_are_404_and_the_101st_is_rate_limited(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        await seed(db_session, workspace.id)
        misses = ["abc", "abcdefghijkl", "abc.def~ghij", "é" * 11, "zzzzzzzzzzz"]
        async with visitor(app, "198.51.100.14") as c:
            for code in misses:
                r = await click(c, f"/l/{code}")
                assert r.status_code == 404, code
                assert error_code(r) == "link_not_found", code
                assert "location" not in r.headers
            for _ in range(100 - len(misses)):  # the first 100 misses are all 404
                r = await click(c, "/l/zzzzzzzzzzz")
                assert (r.status_code, error_code(r)) == (404, "link_not_found")
            r = await click(c, "/l/abc")  # the 101st: every miss above was counted
            assert (r.status_code, error_code(r)) == (429, "rate_limited")
            assert int(r.headers["retry-after"]) >= 1
        async with visitor(app, "198.51.100.15") as c:
            r = await click(c, "/l/abc")
            assert (r.status_code, error_code(r)) == (404, "link_not_found")

    async def test_fr_i7_10_unrouted_paths_never_redirect(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        s = await seed(db_session, workspace.id)
        code = s.links["facebook"].code
        before = await limit_keys(db_session, "link_miss:")
        async with visitor(app, "198.51.100.16") as c:
            for path in ("/l/%2F..", f"/l/{code}/https://evil.example"):
                r = await click(c, path)
                assert r.status_code == 404, path
                assert "location" not in r.headers, path
        assert await limit_keys(db_session, "link_miss:") == before
        assert len(await clicks_of(db_session, s.links["facebook"])) == 0

    async def test_fr_i7_10_query_parameters_never_change_the_target(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        async with visitor(app, "198.51.100.17") as c:
            for query in ("?url=https://evil.example", "?next=//evil.example&to=https://x.example"):
                r = await click(c, f"/l/{link.code}{query}")
                assert r.status_code == 302
                assert r.headers["location"] == link.target_url

    # AC 11: privacy
    async def test_fr_i7_11_no_ip_ua_or_referrer_detail_is_kept(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        ip = "203.0.113.7"
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        with capture_logs() as logs:
            async with visitor(app, ip) as c:
                for ua in (ANDROID, WINDOWS_CHROME):
                    r = await click(c, f"/l/{link.code}", ua, "https://l.instagram.com/?u=secret")
                    assert r.status_code == 302
                assert (await click(c, "/l/zzzzzzzzzzz", ANDROID)).status_code == 404
        clicks = await clicks_of(db_session, link)
        assert len(clicks) == 2
        for row in clicks:
            for value in row.values():
                assert ip not in str(value)
                assert ANDROID not in str(value)
                assert WINDOWS_CHROME not in str(value)
                assert "secret" not in str(value)
        keys = await limit_keys(db_session)
        assert keys  # the miss, IP and burst counters exist
        assert [k for k in keys if ip in k or ANDROID in k or "secret" in k] == []
        assert leaks(logs, ip, ANDROID, WINDOWS_CHROME, "secret") == []

    def test_fr_i7_11_link_clicks_columns_are_exactly_these(self) -> None:
        mod("app.domain")
        base = mod("app.db.base").Base
        assert set(base.metadata.tables["link_clicks"].columns.keys()) == LINK_CLICK_COLUMNS
        assert set(base.metadata.tables["short_links"].columns.keys()) == SHORT_LINK_COLUMNS

    # AC 12: clicks per post
    async def test_fr_i7_12_post_clicks_per_platform(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        s = await seed(db_session, workspace.id, platforms=("instagram", "facebook"))
        await add_clicks(db_session, s.links["facebook"], 2)
        other = await seed(db_session, workspace.id)  # another post's clicks never count
        await add_clicks(db_session, other.links["facebook"], 3)
        token = await sign_in("viewer")
        async with reader(app) as c:
            r = await c.get(f"/v1/posts/{s.post_id}/clicks", headers=as_(token))
        assert r.status_code == 200, r.text
        assert r.json() == {
            "post_id": str(s.post_id),
            "total": 2,
            "platforms": [
                {"platform": "instagram", "links": 0, "clicks": 0},
                {"platform": "facebook", "links": 1, "clicks": 2},
            ],
        }

    async def test_fr_i7_12_post_clicks_platform_order_and_zeros(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        s = await seed(
            db_session,
            workspace.id,
            platforms=("linkedin", "gbp", "facebook", "instagram"),
            linked=("linkedin", "gbp"),
        )
        await add_clicks(db_session, s.links["gbp"], 1)
        async with reader(app) as c:
            r = await c.get(f"/v1/posts/{s.post_id}/clicks", headers=as_(await sign_in("viewer")))
        assert r.status_code == 200, r.text
        assert r.json()["total"] == 1
        assert r.json()["platforms"] == [
            {"platform": "instagram", "links": 0, "clicks": 0},
            {"platform": "facebook", "links": 0, "clicks": 0},
            {"platform": "gbp", "links": 1, "clicks": 1},
            {"platform": "linkedin", "links": 1, "clicks": 0},
        ]

    async def test_fr_i7_12_foreign_and_unknown_posts_are_404(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        foreign = await seed(db_session, await other_workspace(db_session))
        token = await sign_in("viewer")
        async with reader(app) as c:
            for ident in (foreign.post_id, uuid.uuid4()):
                r = await c.get(f"/v1/posts/{ident}/clicks", headers=as_(token))
                assert (r.status_code, error_code(r)) == (404, "post_not_found"), ident

    # AC 13: clicks per brand
    async def brand_clicks(
        self, app: FastAPI, token: str, brand_id: uuid.UUID, query: str = ""
    ) -> httpx.Response:
        async with reader(app) as c:
            return await c.get(f"/v1/brands/{brand_id}/clicks{query}", headers=as_(token))

    async def test_fr_i7_13_default_window_edges(
        self,
        app: FastAPI,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cal = calendar()
        monkeypatch.setattr(cal, "now", lambda: NOW)
        tz = cal.zone("Pacific/Auckland")
        start = cal.to_utc(date(2026, 2, 3), "00:00", tz)  # today - 27
        end = cal.to_utc(date(2026, 3, 3), "00:00", tz)  # today + 1
        brand = await add_brand(db_session, workspace.id, "Pacific/Auckland")
        s = await add_post(db_session, workspace.id, brand)
        link = s.links["facebook"]
        tick = timedelta(microseconds=1)
        for at in (start - tick, start, end - tick, end):
            await add_clicks(db_session, link, 1, at=at)
        r = await self.brand_clicks(app, await sign_in("viewer"), brand)
        assert r.status_code == 200, r.text
        assert r.json() == {
            "brand_id": str(brand),
            "timezone": "Pacific/Auckland",
            "from": "2026-02-03",
            "to": "2026-03-03",
            "total": 2,
            "platforms": [{"platform": "facebook", "clicks": 2}],
            "posts": [{"post_id": str(s.post_id), "clicks": 2}],
        }

    async def test_fr_i7_13_a_partial_query_keeps_the_other_default(
        self,
        app: FastAPI,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(calendar(), "now", lambda: NOW)
        brand = await add_brand(db_session, workspace.id, "Pacific/Auckland")
        token = await sign_in("viewer")
        r = await self.brand_clicks(app, token, brand, "?from=2026-02-20")
        assert r.status_code == 200, r.text
        assert (r.json()["from"], r.json()["to"]) == ("2026-02-20", "2026-03-03")
        r = await self.brand_clicks(app, token, brand, "?to=2026-03-01")
        assert r.status_code == 200, r.text
        assert (r.json()["from"], r.json()["to"]) == ("2026-02-03", "2026-03-01")
        assert (r.json()["total"], r.json()["platforms"], r.json()["posts"]) == (0, [], [])

    async def test_fr_i7_13_top_posts_and_platforms_with_clicks(
        self,
        app: FastAPI,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(calendar(), "now", lambda: NOW)
        brand = await add_brand(db_session, workspace.id)
        top = await add_post(db_session, workspace.id, brand)
        await add_clicks(db_session, top.links["facebook"], 3)
        ones: list[uuid.UUID] = []
        for _ in range(11):
            p = await add_post(
                db_session, workspace.id, brand, platforms=("linkedin",), linked=("linkedin",)
            )
            await add_clicks(db_session, p.links["linkedin"], 1)
            ones.append(p.post_id)
        await add_post(
            db_session, workspace.id, brand, platforms=("instagram",), linked=("instagram",)
        )
        elsewhere = await seed(db_session, workspace.id)  # another brand's clicks never count
        await add_clicks(db_session, elsewhere.links["facebook"], 5)
        r = await self.brand_clicks(app, await sign_in("viewer"), brand)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total"] == 14
        assert body["platforms"] == [
            {"platform": "facebook", "clicks": 3},
            {"platform": "linkedin", "clicks": 11},
        ]
        tied = sorted(ones, key=str)[:9]
        assert body["posts"] == [
            {"post_id": str(top.post_id), "clicks": 3},
            *({"post_id": str(p), "clicks": 1} for p in tied),
        ]

    @pytest.mark.parametrize(
        "query",
        [
            "?from=2026-02-10&to=2026-02-10",  # from >= to
            "?from=2026-02-11&to=2026-02-10",
            "?from=2025-11-01&to=2026-03-03",  # over 92 days
            "?from=1999-12-31&to=2000-01-02",  # before 2000-01-01
            "?from=2026-03-01&to=2026-03-04",  # after tomorrow
            "?from=9999-12-31",
            "?to=0001-01-01",
        ],
    )
    async def test_fr_i7_13_bad_ranges_are_422(
        self,
        query: str,
        app: FastAPI,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(calendar(), "now", lambda: NOW)
        brand = await add_brand(db_session, workspace.id, "Pacific/Auckland")
        r = await self.brand_clicks(app, await sign_in("viewer"), brand, query)
        assert (r.status_code, error_code(r)) == (422, "invalid_range"), r.text

    async def test_fr_i7_13_the_widest_range_is_accepted(
        self,
        app: FastAPI,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(calendar(), "now", lambda: NOW)
        brand = await add_brand(db_session, workspace.id, "Pacific/Auckland")
        r = await self.brand_clicks(
            app, await sign_in("viewer"), brand, "?from=2025-12-01&to=2026-03-03"
        )
        assert r.status_code == 200, r.text  # 92 days, ending tomorrow

    async def test_fr_i7_13_a_foreign_brand_is_404(
        self, app: FastAPI, db_session: AsyncSession, sign_in: SignIn
    ) -> None:
        foreign = await add_brand(db_session, await other_workspace(db_session))
        token = await sign_in("viewer")
        for ident in (foreign, uuid.uuid4()):
            r = await self.brand_clicks(app, token, ident)
            assert (r.status_code, error_code(r)) == (404, "brand_not_found"), ident

    # AC 16: the migration matches the models
    async def test_fr_i7_16_migration_creates_both_tables(self, db_session: AsyncSession) -> None:
        for table, want in (
            ("short_links", SHORT_LINK_COLUMNS),
            ("link_clicks", LINK_CLICK_COLUMNS),
        ):
            found = await rows(
                db_session,
                "SELECT column_name FROM information_schema.columns WHERE table_name = :t",
                t=table,
            )
            assert {r["column_name"] for r in found} == want, table

    async def test_fr_i7_16_constraints(self, db_session: AsyncSession, workspace: Any) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        links = mod("app.domain.links")
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                await add_clicks(db_session, link, 1, ua_class="robot")
        with pytest.raises(IntegrityError):  # one row per (variant, original URL)
            async with db_session.begin_nested():
                db_session.add(
                    links.ShortLink(
                        workspace_id=workspace.id,
                        brand_id=s.brand_id,
                        post_id=s.post_id,
                        post_variant_id=link.post_variant_id,
                        platform="facebook",
                        code=secrets.token_urlsafe(8),
                        url_hash=link.url_hash,
                        short_url="x",
                        target_url="y",
                    )
                )
                await db_session.flush()
        with pytest.raises(IntegrityError):  # codes are unique
            async with db_session.begin_nested():
                db_session.add(
                    links.ShortLink(
                        workspace_id=workspace.id,
                        brand_id=s.brand_id,
                        post_id=s.post_id,
                        post_variant_id=link.post_variant_id,
                        platform="facebook",
                        code=link.code,
                        url_hash="0" * 64,
                        short_url="x",
                        target_url="y",
                    )
                )
                await db_session.flush()


class TestFR_I7Round2:
    async def test_fr_i7_7_location_is_the_stored_target_byte_for_byte(
        self, app: FastAPI, db_session: AsyncSession, workspace: Any
    ) -> None:
        s = await seed(db_session, workspace.id)
        link = s.links["facebook"]
        link.target_url = "https://ex.com/a\\b?items={ramen}|veg^y`z&utm_source=facebook"
        await db_session.flush()
        async with visitor(app, "198.51.100.30") as c:
            r = await click(c, f"/l/{link.code}")
        assert r.status_code == 302, r.text
        assert r.headers["location"] == link.target_url
        assert r.headers["cache-control"] == "no-store"

    async def test_fr_i7_13_a_brand_gone_after_authorize_is_404(
        self, db_session: AsyncSession, workspace: Any
    ) -> None:
        links = mod("app.services.links")
        errors = mod("app.core.errors")
        with pytest.raises(errors.AppError) as exc:
            await links.brand_clicks(db_session, workspace.id, uuid.uuid4(), None, None)
        assert (exc.value.status, exc.value.code) == (404, "brand_not_found")
