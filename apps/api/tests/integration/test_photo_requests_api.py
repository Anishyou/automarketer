"""Photo request link (FR-N1). Modules from the build are imported at call time."""

import hashlib
import importlib
import io
import json
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import AsyncClient, Response
from PIL import Image
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.helpers import SignIn, as_, client_for, make_app

SHOTS_RESTAURANT = [
    {"text": "3 dishes you're proud of", "icon": "dish"},
    {"text": "The room, with the lights on", "icon": "room"},
    {"text": "Your team at work", "icon": "team"},
    {"text": "The entrance from the street", "icon": "door"},
]
SHOTS_DEFAULT = [
    {"text": "A few photos of what you sell", "icon": "camera"},
    {"text": "Inside, with the lights on", "icon": "room"},
    {"text": "Your team at work", "icon": "team"},
    {"text": "The front door or shop front", "icon": "door"},
]


def fake_email() -> Any:
    return importlib.import_module("app.providers.email.fake").FakeEmailProvider()


def email_error() -> type[Exception]:
    err: type[Exception] = importlib.import_module("app.providers.email.base").EmailError
    return err


def exif_jpeg() -> bytes:
    exif = Image.Exif()
    exif[0x0112] = 6
    exif.get_ifd(0x8825)[1] = "N"
    buf = io.BytesIO()
    Image.effect_noise((200, 100), 60).convert("RGB").save(buf, "JPEG", exif=exif)
    return buf.getvalue()


class Env:
    def __init__(
        self, client: AsyncClient, db: AsyncSession, ws: Any, root: Path, app: Any, token: str
    ) -> None:
        self.client, self.db, self.ws, self.root, self.app = client, db, ws, root, app
        self.session = token
        self.brand_id: uuid.UUID
        self.email = fake_email()
        app.state.email = self.email

    async def create(self, **body: Any) -> Response:
        payload = {"email": "Owner@Example.com", "brand_name": "Nori Kitchen", **body}
        return await self.client.post(
            f"/v1/brands/{self.brand_id}/photo-requests", json=payload, headers=as_(self.session)
        )

    async def made(self, **body: Any) -> tuple[str, dict[str, Any]]:
        r = await self.create(**body)
        assert r.status_code == 201, r.text
        data: dict[str, Any] = r.json()
        return str(data["url"]).rsplit("/p/", 1)[1], data

    async def row(self, column: str) -> Any:
        query = text(f"SELECT {column} FROM photo_requests")  # noqa: S608
        return (await self.db.execute(query)).scalar_one()

    async def set(self, **cols: Any) -> None:
        sets = ", ".join(f"{k} = :{k}" for k in cols)
        await self.db.execute(text(f"UPDATE photo_requests SET {sets}"), cols)  # noqa: S608

    async def put(self, token: str, data: bytes, **form: str) -> Response:
        return await self.client.post(
            f"/v1/photo-requests/{token}/files",
            files={"file": ("a.jpg", data, "image/jpeg")},
            data=form,
        )

    async def pin(self, token: str, pin: str) -> Response:
        return await self.client.post(f"/v1/photo-requests/{token}/pin", json={"pin": pin})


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
        e = Env(c, db_session, workspace, tmp_path, app, await sign_in("editor"))
        brand = importlib.import_module("app.domain.brands").Brand(
            workspace_id=workspace.id, website_url="https://example.com/"
        )
        db_session.add(brand)
        await db_session.flush()
        e.brand_id = brand.id
        yield e


def code(r: Response) -> str:
    return str(r.json()["error"]["code"])


class TestFR_N1:
    async def test_fr_n1_create_returns_link_pin_and_expiry(self, env: Env) -> None:
        r = await env.create(vertical="restaurant", pin=True)
        assert r.status_code == 201
        body = r.json()
        assert body["url"].startswith("http://localhost:5111/p/")
        assert re.fullmatch(r"\d{4}", body["pin"])
        expires = datetime.fromisoformat(body["expires_at"])
        assert abs(expires - (datetime.now(UTC) + timedelta(days=7))) < timedelta(minutes=1)
        token = body["url"].rsplit("/p/", 1)[1]
        assert await env.row("token_hash") == hashlib.sha256(token.encode()).hexdigest()
        dump = (
            await env.db.execute(text("SELECT row_to_json(p)::text FROM photo_requests p"))
        ).scalar_one()
        assert token not in dump

    async def test_fr_n1_email_sent_with_link_without_pin(self, env: Env) -> None:
        _, body = await env.made(pin=True)
        assert len(env.email.sent) == 1
        mail = env.email.sent[0]
        assert mail.to == "owner@example.com"
        assert mail.subject == "Send photos to Nori Kitchen"
        assert body["url"] in mail.text
        assert re.search(r"This link works until \d{1,2} [A-Z][a-z]{2}\.", mail.text)
        assert body["pin"] not in mail.text
        _, no_pin = await env.made(pin=False)
        assert no_pin["pin"] is None

    async def test_fr_n1_email_failure_creates_nothing(self, env: Env) -> None:
        class Broken(type(env.email)):  # type: ignore[misc]
            async def send(self, email: Any) -> None:
                raise email_error()("down")

        env.app.state.email = Broken()
        r = await env.create()
        assert r.status_code == 502
        assert code(r) == "email_failed"
        assert r.json()["error"]["message"] == "We couldn't send the email. Try again."
        n = (await env.db.execute(text("SELECT count(*) FROM photo_requests"))).scalar_one()
        assert n == 0

    @pytest.mark.parametrize(
        "bad",
        [
            {"email": "not-an-email"},
            {"brand_name": ""},
            {"brand_name": "x" * 121},
            {"brand_name": "Nori\r\nBcc: x@y.co"},
        ],
    )
    async def test_fr_n1_create_rejects_bad_input(self, env: Env, bad: dict[str, str]) -> None:
        assert (await env.create(**bad)).status_code == 422
        assert env.email.sent == []

    async def test_fr_n1_public_read_shows_shot_list(self, env: Env) -> None:
        token, _ = await env.made(vertical="restaurant", pin=True)
        r = await env.client.get(f"/v1/photo-requests/{token}")
        assert r.status_code == 200
        body = r.json()
        assert body["brand_name"] == "Nori Kitchen"
        assert body["shots"] == SHOTS_RESTAURANT
        assert body["pin_required"] is True
        assert body["files_received"] == 0
        assert body["max_files"] == 30
        assert "pin" not in body
        assert "email" not in body
        other, _ = await env.made(vertical="plumber")
        read = await env.client.get(f"/v1/photo-requests/{other}")
        assert read.json()["shots"] == SHOTS_DEFAULT

    async def test_fr_n1_unknown_link_is_404(self, env: Env) -> None:
        for r in (
            await env.client.get("/v1/photo-requests/nope"),
            await env.client.get("/v1/photo-requests/" + "a" * 200),
            await env.pin("nope", "1234"),
        ):
            assert r.status_code == 404
            assert code(r) == "photo_request_not_found"

    async def test_fr_n1_expired_link_is_410(self, env: Env) -> None:
        token, _ = await env.made(pin=True)
        await env.set(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        for r in (
            await env.client.get(f"/v1/photo-requests/{token}"),
            await env.pin(token, "0000"),
            await env.put(token, exif_jpeg()),
        ):
            assert r.status_code == 410
            assert code(r) == "photo_request_expired"
            details = r.json()["error"]["details"]
            assert set(details) == {"brand_name", "sender_name", "sender_email"}
            assert details["brand_name"] == "Nori Kitchen"
            assert details["sender_name"] == "Nori Kitchen"  # the workspace name
            assert "@" in details["sender_email"]

    async def test_fr_n1_upload_strips_exif_and_orients(self, env: Env) -> None:
        token, _ = await env.made()
        r = await env.put(token, exif_jpeg())
        assert r.status_code == 201
        assert set(r.json()) >= {"id", "name"}
        row = (
            (
                await env.db.execute(
                    text(
                        "SELECT id, source, created_by, rights_confirmed_at, width, height"
                        " FROM assets WHERE id = :id"
                    ),
                    {"id": uuid.UUID(r.json()["id"])},
                )
            )
            .mappings()
            .one()
        )
        assert row["source"] == "owner"
        assert row["created_by"] is None
        assert row["rights_confirmed_at"] is not None
        assert (row["width"], row["height"]) == (100, 200)
        derived = (
            await env.db.execute(
                text("SELECT count(*) FROM assets WHERE id <> :id"), {"id": row["id"]}
            )
        ).scalar_one()
        assert derived == 5
        images = 0
        for f in env.root.rglob("*"):
            if f.is_file():
                images += 1
                assert len(Image.open(f).getexif()) == 0
        assert images >= 1
        assert await env.row("files_received") == 1

    @pytest.mark.parametrize(
        "data", [b"%PDF-1.4\n" + b"0" * 64, b"\0\0\0\x18ftypisom\0\0\0\0isom" + b"\0" * 16]
    )
    async def test_fr_n1_upload_rejects_non_images_without_counting(
        self, env: Env, data: bytes
    ) -> None:
        token, _ = await env.made()
        r = await env.put(token, data)
        assert r.status_code == 415
        assert code(r) == "unsupported_media_type"
        assert await env.row("files_received") == 0

    async def test_fr_n1_thirty_file_cap(self, env: Env) -> None:
        token, _ = await env.made()
        await env.set(files_received=29)
        assert (await env.put(token, exif_jpeg())).status_code == 201
        r = await env.put(token, exif_jpeg())
        assert r.status_code == 410
        assert code(r) == "photo_request_used_up"
        g = await env.client.get(f"/v1/photo-requests/{token}")
        assert g.status_code == 410
        assert code(g) == "photo_request_used_up"

    async def test_fr_n1_pin_required_and_locked(self, env: Env) -> None:
        token, body = await env.made(pin=True)
        right = body["pin"]
        wrong = "0000" if right != "0000" else "1111"
        for r in (await env.put(token, exif_jpeg()), await env.put(token, exif_jpeg(), pin=wrong)):
            assert r.status_code == 422
            assert code(r) == "wrong_pin"
        assert (await env.put(token, exif_jpeg(), pin=right)).status_code == 201
        assert (await env.pin(token, right)).status_code == 204
        assert (await env.pin(token, wrong)).status_code == 422
        for odd in ("４８２１", "é"):
            r = await env.pin(token, odd)
            assert r.status_code == 422
            assert code(r) == "wrong_pin"
        for _ in range(10):
            await env.pin(token, wrong)
        for r in (
            await env.pin(token, right),
            await env.put(token, exif_jpeg(), pin=right),
            await env.client.get(f"/v1/photo-requests/{token}"),
        ):
            assert r.status_code == 410
            assert code(r) == "photo_request_used_up"

    async def test_fr_n1_pin_route_without_pin_is_204(self, env: Env) -> None:
        token, _ = await env.made(pin=False)
        assert (await env.pin(token, "")).status_code == 204

    async def test_fr_n1_token_never_logged(
        self, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        token, body = await env.made(pin=True)
        await env.put(token, exif_jpeg(), pin=body["pin"])
        out = capsys.readouterr()
        logs = out.out + out.err
        assert token not in logs
        assert "owner@example.com" not in logs.lower()
        assert f'"{body["pin"]}"' not in logs
        paths = []
        for line in logs.splitlines():
            if line.startswith("{"):
                parsed = json.loads(line)
                if parsed.get("event") == "request_finished":
                    paths.append(parsed["path"])
        assert "/v1/photo-requests/{token}/files" in paths
