"""Asset pipeline API (FR-C1..C5, NFR-S2, NFR-S5). Assumes app.api.assets exposes the FastAPI
dependency `get_http_client` (returns a SafeHttpClient) that these tests override."""

import importlib
import io
import re
import struct
import uuid
import zlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import AsyncClient, Response
from PIL import Image
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.safe_http import SafeHttpClient
from app.providers.storage.keys import KEY_RE, asset_key
from tests.fixtures.crawl_site import Site
from tests.helpers import SignIn, as_, client_for, make_app

MIB = 1024 * 1024
TOO_LARGE = "Too large. Images can be up to 25 MB."


def jpeg(w: int = 1600, h: int = 800, **save: Any) -> bytes:
    buf = io.BytesIO()
    Image.effect_noise((w, h), 60).convert("RGB").save(buf, "JPEG", **save)
    return buf.getvalue()


def png(w: int = 64, h: int = 64, colour: Any = "red") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, "PNG")
    return buf.getvalue()


def png_of(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class Env:
    def __init__(
        self, client: AsyncClient, db: AsyncSession, ws: Any, root: Path, app: Any
    ) -> None:
        self.client, self.db, self.ws, self.root, self.app = client, db, ws, root, app
        self.site = Site()
        self.token = ""
        self.brand_id: uuid.UUID

    @property
    def h(self) -> dict[str, str]:
        return as_(self.token)

    async def upload(
        self, data: bytes, name: str = "photo.jpg", *, logo: bool = False, token: str | None = None
    ) -> Response:
        return await self.client.post(
            f"/v1/brands/{self.brand_id}/assets",
            files={"file": (name, data, "image/jpeg")},
            data={"logo": "true" if logo else "false"},
            headers=as_(token) if token else self.h,
        )

    async def made(self, data: bytes | None = None, **kw: Any) -> dict[str, Any]:
        r = await self.upload(data or jpeg(), **kw)
        assert r.status_code == 201, r.text
        body: dict[str, Any] = r.json()
        return body

    def key(self, body: dict[str, Any]) -> str:
        ext = body["content_type"].split("/")[1]
        ext = {"jpeg": "jpg", "quicktime": "mov"}.get(ext, ext)
        return asset_key(self.ws.id, self.brand_id, uuid.UUID(body["id"]), ext)

    async def count(self) -> int:
        return int((await self.db.execute(text("SELECT count(*) FROM assets"))).scalar_one())


@pytest.fixture
async def env(
    db_session: AsyncSession, workspace: Any, sign_in: SignIn, tmp_path: Path
) -> AsyncIterator[Env]:
    app = make_app(storage_local_root=tmp_path)

    async def override() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
    async with client_for(app) as c:
        c.base_url = httpx.URL("https://test")
        e = Env(c, db_session, workspace, tmp_path, app)
        app.dependency_overrides[importlib.import_module("app.api.assets").get_http_client] = (
            lambda: e.site.client()
        )
        brand = importlib.import_module("app.domain.brands").Brand(
            workspace_id=workspace.id, website_url="https://example.com/"
        )
        db_session.add(brand)
        await db_session.flush()
        e.brand_id = brand.id
        e.token = await sign_in("editor")
        yield e


MP4 = b"\0\0\0\x18ftypisom\0\0\0\0isom" + b"\0" * 16
MOV = b"\0\0\0\x14ftypqt  \0\0\0\0qt  " + b"\0" * 16
WEBM = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm" + b"\0" * 30
BINARY = {
    "mp4": ("video", MP4),
    "mov": ("video", MOV),
    "webm": ("video", WEBM),
    "woff2": ("font", b"wOF2" + b"\1" * 40),
    "otf": ("font", b"OTTO" + b"\1" * 40),
    "ttf": ("font", b"\0\x01\0\0" + b"\1" * 40),
}


class TestFR_C1:
    async def test_fr_c1_1_sniffs_bytes_not_name_or_content_type(self, env: Env) -> None:
        body = await env.made(png(), name="photo.jpg")
        assert body["content_type"] == "image/png"
        assert (env.root / env.key(body)).read_bytes().startswith(b"\x89PNG")

    async def test_fr_c1_1_html_is_415_and_writes_nothing(self, env: Env) -> None:
        r = await env.upload(b"<html><script>1</script></html>", name="evil.jpg")
        assert r.status_code == 415
        assert r.json()["error"]["code"] == "unsupported_media_type"
        assert r.json()["error"]["message"] == (
            "We can't use this file type. Upload images, videos, logos or fonts."
        )
        assert await env.count() == 0
        assert not list(env.root.rglob("*.*"))

    async def test_fr_c1_2_strips_exif_xmp_and_trailing_payload(self, env: Env) -> None:
        exif = Image.Exif()
        exif[0x0112] = 1
        exif.get_ifd(0x8825)[1] = "N"
        buf = io.BytesIO()
        Image.effect_noise((200, 100), 60).convert("RGB").save(
            buf, "JPEG", exif=exif, xmp=b"<x:xmpmeta xmlns:x='adobe:ns:meta/'></x:xmpmeta>"
        )
        body = await env.made(buf.getvalue() + b"<script>alert(1)</script>")
        stored = await env.app.state.storage.get(env.key(body))
        for needle in (b"Exif", b"<x:xmpmeta", b"<script"):
            assert needle not in stored
        assert len(Image.open(io.BytesIO(stored)).getexif()) == 0

    async def test_fr_c1_2_applies_exif_orientation(self, env: Env) -> None:
        exif = Image.Exif()
        exif[0x0112] = 6
        buf = io.BytesIO()
        Image.new("RGB", (100, 50), "blue").save(buf, "JPEG", exif=exif)
        body = await env.made(buf.getvalue())
        assert (body["width"], body["height"]) == (50, 100)
        stored = await env.app.state.storage.get(env.key(body))
        assert Image.open(io.BytesIO(stored)).size == (50, 100)

    async def test_fr_c1_3_over_25_mib_is_413(self, env: Env) -> None:
        r = await env.upload(b"\xff\xd8\xff" + b"\0" * (25 * MIB - 2))
        assert r.status_code == 413
        assert r.json()["error"]["code"] == "file_too_large"
        assert r.json()["error"]["message"] == TOO_LARGE
        assert await env.count() == 0

    async def test_fr_c1_3_huge_pixel_header_is_422(self, env: Env) -> None:
        ihdr = b"IHDR" + struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0)
        data = (
            b"\x89PNG\r\n\x1a\n"
            + struct.pack(">I", 13)
            + ihdr
            + struct.pack(">I", zlib.crc32(ihdr))
        )
        r = await env.upload(data, name="a.png")
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "image_too_large"

    async def test_fr_c1_3_truncated_jpeg_is_invalid_image(self, env: Env) -> None:
        raw = jpeg(400, 400)
        r = await env.upload(raw[: len(raw) // 2])
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_image"
        assert r.json()["error"]["message"] == "We couldn't read this image."
        assert await env.count() == 0

    @pytest.mark.parametrize("ext", sorted(BINARY))
    async def test_fr_c1_4_videos_and_fonts_are_stored_verbatim(self, env: Env, ext: str) -> None:
        kind, data = BINARY[ext]
        body = await env.made(data, name=f"file.{ext}")
        assert body["type"] == kind
        assert body["derived"] == []
        assert env.key(body).endswith(f".{ext}")
        assert await env.app.state.storage.get(env.key(body)) == data

    @pytest.mark.parametrize("name", ["../../etc/passwd", "a/b\\c.png", "x\x00.png"])
    async def test_fr_c1_5_hostile_names_never_reach_the_key(self, env: Env, name: str) -> None:
        body = await env.made(png(), name=name)
        assert KEY_RE.fullmatch(env.key(body))
        assert not re.search(r"[\x00-\x1f\x7f]", body["name"])
        assert {p.name for p in env.root.iterdir()} <= {"ws"}

    async def test_fr_c1_6_failed_put_removes_written_objects(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = env.app.state.storage
        real_put, calls = storage.put, 0

        async def flaky_put(key: str, data: bytes) -> None:
            nonlocal calls
            calls += 1
            if calls == 3:
                raise OSError("disk full")
            await real_put(key, data)

        monkeypatch.setattr(storage, "put", flaky_put)
        with pytest.raises(OSError):
            await env.upload(jpeg(400, 400))
        assert calls == 3
        assert not [p for p in env.root.rglob("*") if p.is_file()]


class TestFR_C3:
    async def test_fr_c3_6_derived_set_for_a_photo(self, env: Env) -> None:
        body = await env.made(jpeg(1600, 800))
        d = {x["variant"]: x for x in body["derived"]}
        assert list(d) == ["thumbnail", "1:1", "4:5", "9:16", "16:9"]
        caps = {
            "1:1": (1, 1, 1080, 1080),
            "4:5": (4, 5, 1080, 1350),
            "9:16": (9, 16, 1080, 1920),
            "16:9": (16, 9, 1920, 1080),
        }
        assert d["thumbnail"]["width"] <= 512 and d["thumbnail"]["height"] <= 512
        for v, (aw, ah, mw, mh) in caps.items():
            w, h = d[v]["width"], d[v]["height"]
            assert abs(w * ah - h * aw) <= max(aw, ah) * 2
            assert w <= mw and h <= mh
        for x in body["derived"]:
            r = await env.client.get(f"/v1/assets/{x['id']}", headers=env.h)
            assert r.status_code == 200
            assert r.json()["parent_id"] == body["id"]

    async def test_fr_c3_6_never_upscales(self, env: Env) -> None:
        body = await env.made(jpeg(300, 300))
        for x in body["derived"]:
            assert x["width"] <= 300 and x["height"] <= 300

    async def test_fr_c3_6_logo_gets_only_a_thumbnail(self, env: Env) -> None:
        body = await env.made(png(600, 300), name="logo.png", logo=True)
        assert body["type"] == "logo"
        assert [x["variant"] for x in body["derived"]] == ["thumbnail"]

    async def test_fr_c3_7_api_colours_and_focal_match_unit_rules(self, env: Env) -> None:
        img = Image.new("RGB", (1600, 800), "white")
        img.paste(Image.new("RGB", (100, 100), "black"), (100, 350))
        body = await env.made(png_of(img), name="s.png")
        assert body["focal"]["x"] < 0.2
        flat = await env.made(png(200, 200, "white"), name="f.png")
        assert flat["focal"] == {"x": 0.5, "y": 0.5}
        two = Image.new("RGB", (400, 400), "#ff0000")
        two.paste(Image.new("RGB", (400, 100), "#0000ff"), (0, 300))
        body = await env.made(png_of(two), name="c.png")
        assert body["colours"] == ["#ff0000", "#0000ff"]

    async def test_fr_c3_12_patch_tags_and_alt_text(self, env: Env) -> None:
        a = await env.made(png())
        url = f"/v1/assets/{a['id']}"
        r = await env.client.patch(
            url, json={"tags": [" menu ", "menu", "Hero"], "alt_text": "Ramen"}, headers=env.h
        )
        assert r.status_code == 200
        assert r.json()["tags"] == ["menu", "Hero"]
        assert r.json()["alt_text"] == "Ramen"
        for bad in (
            {"tags": [f"t{i}" for i in range(21)]},
            {"tags": ["x" * 51]},
            {"alt_text": "x" * 1001},
            {"name": "x"},
        ):
            assert (await env.client.patch(url, json=bad, headers=env.h)).status_code == 422


class TestFR_C2:
    async def crawled(
        self, env: Env, url: str = "https://example.com/img/hero.png", **kw: Any
    ) -> Response:
        return await env.client.post(
            f"/v1/brands/{env.brand_id}/assets/crawled", json={"url": url, **kw}, headers=env.h
        )

    @pytest.mark.parametrize("extra", [{}, {"rights_confirmed": False}])
    async def test_fr_c2_8_rights_required(self, env: Env, extra: dict[str, Any]) -> None:
        env.site.add("/img/hero.png", png(), content_type="image/png")
        r = await self.crawled(env, **extra)
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "rights_not_confirmed"
        assert env.site.requests == []
        assert await env.count() == 0

    async def test_fr_c2_8_database_refuses_unconfirmed_crawled_rows(self, env: Env) -> None:
        asset = importlib.import_module("app.domain.assets").Asset(
            workspace_id=env.ws.id,
            brand_id=env.brand_id,
            variant="original",
            type="image",
            source="crawled",
            name="x",
            ext="png",
            size_bytes=1,
        )
        with pytest.raises(IntegrityError):
            async with env.db.begin_nested():
                env.db.add(asset)
                await env.db.flush()

    async def test_fr_c2_9_import_with_rights(self, env: Env) -> None:
        env.site.add("/img/hero.png", png(600, 400), content_type="image/png")
        r = await self.crawled(env, rights_confirmed=True)
        assert r.status_code == 201, r.text
        b = r.json()
        assert b["source"] == "crawled"
        assert b["origin_url"] == "https://example.com/img/hero.png"
        assert b["name"] == "hero.png"
        assert b["rights_confirmed_at"] is not None
        assert b["rights_confirmed_by"] == b["created_by"]
        assert {x["variant"] for x in b["derived"]} >= {"thumbnail", "1:1"}
        assert len(env.site.requests) == 1
        assert env.site.requests[0].headers["user-agent"].startswith("AutoMarketerBot/1.0")

    async def test_fr_c2_9_404_html_and_private_host(self, env: Env) -> None:
        r = await self.crawled(env, rights_confirmed=True)
        assert (r.status_code, r.json()["error"]["code"]) == (422, "image_unavailable")
        env.site.add("/img/hero.png", b"<html>no</html>")
        assert (await self.crawled(env, rights_confirmed=True)).status_code == 415

        async def private(host: str, port: int) -> list[str]:
            return ["10.0.0.1"]

        env.app.dependency_overrides[importlib.import_module("app.api.assets").get_http_client] = (
            # Site.client() fixes the resolver, so the client is built here with the private one.
            lambda: SafeHttpClient(
                resolver=private, transport=httpx.MockTransport(env.site._handle)
            )
        )
        r = await self.crawled(env, "https://internal.example/a.png", rights_confirmed=True)
        assert (r.status_code, r.json()["error"]["code"]) == (422, "blocked_address")


class TestFR_C4:
    async def test_fr_c4_10_children_hidden_and_pages_newest_first(self, env: Env) -> None:
        ids = [(await env.made(png(), name=f"{i}.png"))["id"] for i in range(5)]
        gone = await env.client.delete(f"/v1/assets/{ids[4]}", headers=env.h)
        assert gone.status_code == 204
        seen: list[str] = []
        cursor = ""
        while True:
            r = await env.client.get(
                f"/v1/brands/{env.brand_id}/assets?limit=2&cursor={cursor}", headers=env.h
            )
            assert r.status_code == 200
            seen += [i["id"] for i in r.json()["items"]]
            nxt = r.json()["next_cursor"]
            if nxt is None:
                break
            cursor = nxt
        assert seen == ids[:4][::-1]

    async def test_fr_c4_11_soft_delete_and_restore(self, env: Env) -> None:
        body = await env.made(jpeg(400, 400))
        aid, kids = body["id"], [x["id"] for x in body["derived"]]
        c, h = env.client, env.h
        assert (await c.delete(f"/v1/assets/{kids[0]}", headers=h)).status_code == 204
        assert (await c.delete(f"/v1/assets/{aid}", headers=h)).status_code == 204
        for path in (aid, f"{aid}/url", kids[1]):
            r = await c.get(f"/v1/assets/{path}", headers=h)
            assert (r.status_code, r.json()["error"]["code"]) == (404, "asset_not_found")
        r = await c.patch(f"/v1/assets/{aid}", json={"tags": []}, headers=h)
        assert r.status_code == 404
        assert await env.app.state.storage.get(env.key(body))
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert (await c.get(f"/v1/assets/{kids[1]}", headers=h)).status_code == 200
        assert (await c.get(f"/v1/assets/{kids[0]}", headers=h)).status_code == 404

    async def test_fr_c4_11_restore_after_30_days_is_404(self, env: Env) -> None:
        body = await env.made(png())
        await env.client.delete(f"/v1/assets/{body['id']}", headers=env.h)
        await env.db.execute(
            text("UPDATE assets SET deleted_at = now() - interval '31 days' WHERE id = :i"),
            {"i": uuid.UUID(body["id"])},
        )
        r = await env.client.post(f"/v1/assets/{body['id']}/restore", headers=env.h)
        assert r.status_code == 404

    async def _state(self, env: Env, *ids: str) -> list[tuple[bool, bool]]:
        """(is deleted, deleted_with_parent) of each asset, read by SQL."""
        out = []
        for i in ids:
            row = (
                await env.db.execute(
                    text("SELECT deleted_at, deleted_with_parent FROM assets WHERE id = :i"),
                    {"i": uuid.UUID(i)},
                )
            ).one()
            out.append((row[0] is not None, row[1]))
        return out

    async def _same_stamp(self, env: Env, child: str, parent: str) -> None:
        """Force the child's deleted_at to the parent's, as one clock tick would."""
        await env.db.execute(
            text(
                "UPDATE assets SET deleted_at = (SELECT deleted_at FROM assets WHERE id = :p) "
                "WHERE id = :c"
            ),
            {"p": uuid.UUID(parent), "c": uuid.UUID(child)},
        )

    async def test_fr_c4_11_restore_leaves_a_child_deleted_on_its_own_in_the_same_tick(
        self, env: Env
    ) -> None:
        body = await env.made(jpeg(400, 400))
        aid, kids = body["id"], [x["id"] for x in body["derived"]]
        c, h = env.client, env.h
        assert (await c.delete(f"/v1/assets/{kids[0]}", headers=h)).status_code == 204
        assert (await c.delete(f"/v1/assets/{aid}", headers=h)).status_code == 204
        await self._same_stamp(env, kids[0], aid)
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert (await c.get(f"/v1/assets/{kids[0]}", headers=h)).status_code == 404
        assert (await c.get(f"/v1/assets/{kids[1]}", headers=h)).status_code == 200

    async def test_fr_c4_11_an_own_delete_clears_a_flag_set_after_loading(self, env: Env) -> None:
        body = await env.made(jpeg(400, 400))
        aid, kid = body["id"], body["derived"][0]["id"]
        c, h = env.client, env.h
        await env.db.execute(
            text("UPDATE assets SET deleted_with_parent = true WHERE id = :i"),
            {"i": uuid.UUID(kid)},
        )
        assert (await c.delete(f"/v1/assets/{kid}", headers=h)).status_code == 204
        assert await self._state(env, kid) == [(True, False)]
        assert (await c.delete(f"/v1/assets/{aid}", headers=h)).status_code == 204
        await self._same_stamp(env, kid, aid)
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert (await c.get(f"/v1/assets/{kid}", headers=h)).status_code == 404

    async def test_fr_c4_11_a_delete_flags_only_the_children_it_removed(self, env: Env) -> None:
        from app.domain.video import VideoScene, VideoScript
        from app.providers.video.base import RenderedVideo
        from app.providers.video.fake import FAKE_MP4
        from app.services import assets

        body = await env.made(jpeg(400, 400))
        aid, kids = body["id"], [x["id"] for x in body["derived"]]
        c, h = env.client, env.h
        assert (await c.delete(f"/v1/assets/{kids[0]}", headers=h)).status_code == 204
        video = await assets.create_rendered(
            env.db,
            env.app.state.storage,
            env.ws.id,
            env.brand_id,
            RenderedVideo(FAKE_MP4, 1080, 1920, 9.0, 30, "h264"),
            name="slideshow.mp4",
            source="uploaded",
            script=VideoScript(template="clean", scenes=[VideoScene(asset_id=uuid.UUID(aid))]),
        )
        vid = str(video.id)
        assert (await c.delete(f"/v1/assets/{aid}", headers=h)).status_code == 204
        live = await self._state(env, *kids[1:])
        assert live == [(True, True)] * len(kids[1:])
        assert await self._state(env, kids[0], aid, vid) == [(True, False)] * 3
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert await self._state(env, vid) == [(True, False)]

    async def test_fr_c4_11_restore_clears_the_flags(self, env: Env) -> None:
        body = await env.made(jpeg(400, 400))
        aid, kids = body["id"], [x["id"] for x in body["derived"]]
        c, h = env.client, env.h
        assert (await c.delete(f"/v1/assets/{aid}", headers=h)).status_code == 204
        assert await self._state(env, *kids) == [(True, True)] * len(kids)
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert await self._state(env, *kids, aid) == [(False, False)] * (len(kids) + 1)

    async def test_fr_c4_11_a_single_row_restore_clears_its_flag(self, env: Env) -> None:
        body = await env.made(jpeg(400, 400))
        aid, kids = body["id"], [x["id"] for x in body["derived"]]
        kid = kids[0]
        c, h = env.client, env.h
        assert (await c.delete(f"/v1/assets/{aid}", headers=h)).status_code == 204
        assert (await c.post(f"/v1/assets/{kid}/restore", headers=h)).status_code == 200
        assert await self._state(env, kid) == [(False, False)]
        assert (await c.delete(f"/v1/assets/{kid}", headers=h)).status_code == 204
        await self._same_stamp(env, kid, aid)
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert (await c.get(f"/v1/assets/{kid}", headers=h)).status_code == 404
        # A restore of a live asset writes nothing.
        before = await self._state(env, aid, *kids)
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert await self._state(env, aid, *kids) == before

    async def test_fr_c4_11_a_second_delete_restores_only_its_own_children(self, env: Env) -> None:
        body = await env.made(jpeg(400, 400))
        aid, kids = body["id"], [x["id"] for x in body["derived"]]
        c, h = env.client, env.h
        assert (await c.delete(f"/v1/assets/{aid}", headers=h)).status_code == 204
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert (await c.delete(f"/v1/assets/{kids[0]}", headers=h)).status_code == 204
        assert (await c.delete(f"/v1/assets/{aid}", headers=h)).status_code == 204
        await self._same_stamp(env, kids[0], aid)
        assert (await c.post(f"/v1/assets/{aid}/restore", headers=h)).status_code == 200
        assert (await c.get(f"/v1/assets/{kids[0]}", headers=h)).status_code == 404
        for k in kids[1:]:
            assert (await c.get(f"/v1/assets/{k}", headers=h)).status_code == 200


class TestFR_C5:
    async def test_fr_c5_13_signed_url_serves_bytes_and_rejects_bad_sig(self, env: Env) -> None:
        body = await env.made(jpeg(400, 400))
        path = ""
        for aid in (body["id"], body["derived"][0]["id"]):
            r = await env.client.get(f"/v1/assets/{aid}/url", headers=env.h)
            assert r.status_code == 200
            out = r.json()
            ahead = datetime.fromisoformat(out["expires_at"]) - datetime.now(UTC)
            assert 800 < ahead.total_seconds() <= 900
            path = httpx.URL(out["url"]).raw_path.decode()
            got = await env.client.get(path)
            assert got.status_code == 200
            assert got.headers["content-type"].startswith("image/jpeg")
            assert got.content.startswith(b"\xff\xd8")
        i = path.index("sig=") + 4
        tampered = path[:i] + ("0" if path[i] != "0" else "1") + path[i + 1 :]
        assert (await env.client.get(tampered)).status_code == 403


class TestNFR_S5:
    async def test_nfr_s5_14_viewer_reads_but_cannot_write(self, env: Env, sign_in: SignIn) -> None:
        body = await env.made(png())
        aid, tok = body["id"], await sign_in("viewer")
        v, c = as_(tok), env.client
        assert (await c.get(f"/v1/brands/{env.brand_id}/assets", headers=v)).status_code == 200
        assert (await c.get(f"/v1/assets/{aid}", headers=v)).status_code == 200
        assert (await c.get(f"/v1/assets/{aid}/url", headers=v)).status_code == 200
        crawled = {"url": "https://example.com/a.png", "rights_confirmed": True}
        writes = [
            await env.upload(png(), token=tok),
            await c.post(f"/v1/brands/{env.brand_id}/assets/crawled", json=crawled, headers=v),
            await c.patch(f"/v1/assets/{aid}", json={"tags": []}, headers=v),
            await c.delete(f"/v1/assets/{aid}", headers=v),
            await c.post(f"/v1/assets/{aid}/restore", headers=v),
        ]
        for r in writes:
            assert (r.status_code, r.json()["error"]["code"]) == (403, "forbidden")

    async def test_nfr_s5_14_foreign_user_and_malformed_ids_get_404(
        self, env: Env, sign_in: SignIn
    ) -> None:
        body = await env.made(png())
        aid, tok = body["id"], await sign_in(None)
        o, c = as_(tok), env.client
        calls = [
            (await c.get(f"/v1/brands/{env.brand_id}/assets", headers=o), "brand_not_found"),
            (await env.upload(png(), token=tok), "brand_not_found"),
            (await c.get(f"/v1/assets/{aid}", headers=o), "asset_not_found"),
            (await c.get(f"/v1/assets/{aid}/url", headers=o), "asset_not_found"),
            (await c.patch(f"/v1/assets/{aid}", json={"tags": []}, headers=o), "asset_not_found"),
            (await c.delete(f"/v1/assets/{aid}", headers=o), "asset_not_found"),
            (await c.post(f"/v1/assets/{aid}/restore", headers=o), "asset_not_found"),
            (await c.get("/v1/assets/not-a-uuid", headers=env.h), "asset_not_found"),
        ]
        for r, code in calls:
            assert (r.status_code, r.json()["error"]["code"]) == (404, code)


class TestFR_E4:
    async def test_fr_e4_10_overlay_children_are_never_listed_as_renditions(self, env: Env) -> None:
        body = await env.made(jpeg(400, 400))
        base = uuid.UUID(body["id"])
        composite = importlib.import_module("app.domain.assets").Asset(
            workspace_id=env.ws.id,
            brand_id=env.brand_id,
            parent_id=base,
            variant="overlay",
            type="image",
            source="uploaded",
            name="photo.jpg",
            ext="jpg",
            size_bytes=10,
            width=1080,
            height=1350,
        )
        env.db.add(composite)
        await env.db.flush()
        c, h = env.client, env.h

        async def derived(path: str) -> list[str]:
            r = await c.get(path, headers=h)
            assert r.status_code == 200, r.text
            found = r.json()["items"][0] if "items" in r.json() else r.json()
            return [d["variant"] for d in found["derived"]]

        async def check() -> None:
            seen = await derived(f"/v1/assets/{base}")
            assert seen and "overlay" not in seen
            assert await derived(f"/v1/brands/{env.brand_id}/assets") == seen

        r = await c.get(f"/v1/assets/{composite.id}", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["variant"] == "overlay"
        await check()
        assert (await c.delete(f"/v1/assets/{base}", headers=h)).status_code == 204
        assert (await c.get(f"/v1/assets/{composite.id}", headers=h)).status_code == 404
        assert (await c.post(f"/v1/assets/{base}/restore", headers=h)).status_code == 200
        r = await c.get(f"/v1/assets/{composite.id}", headers=h)
        assert r.status_code == 200, r.text
        await check()
