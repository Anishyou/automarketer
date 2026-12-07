import asyncio
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit, urlunsplit

from starlette.routing import Mount

from app.main import app as main_app
from tests.helpers import API_ROOT, BRAND_ID, VALID_KEY, WS_ID, client_for, make_app

OTHER_KEY = f"ws/{WS_ID}/brand/{BRAND_ID}/asset/0190a1b2-c3d4-7e5f-8a9b-000000000001.jpg"
FAR_FUTURE = 9_999_999_999


def request_target(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(("", "", parts.path, parts.query, ""))


def with_query(url: str, **changes: str) -> str:
    parts = urlsplit(url)
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    query.update(changes)
    return urlunsplit(
        ("", "", parts.path, "&".join(f"{k}={quote(v, safe='')}" for k, v in query.items()), "")
    )


class TestFR_C5:
    async def test_fr_c5_9_signed_url_serves_the_bytes(self, tmp_path: Path) -> None:
        app = make_app(storage_local_root=tmp_path)
        await app.state.storage.put(VALID_KEY, b"img")
        url = await app.state.storage.signed_url(VALID_KEY)
        async with client_for(app) as c:
            response = await c.get(request_target(url))
        assert response.status_code == 200
        assert response.content == b"img"
        assert response.headers["content-type"] == "image/jpeg"

    async def test_fr_c5_10_bad_signatures_are_403_with_one_message(self, tmp_path: Path) -> None:
        root = tmp_path / "root"
        app = make_app(storage_local_root=root)
        storage = app.state.storage
        await storage.put(VALID_KEY, b"img")
        await storage.put(OTHER_KEY, b"other")
        (tmp_path / "secret.txt").write_text("TOP-SECRET")
        (root / "secret.txt").write_text("TOP-SECRET")

        url = await storage.signed_url(VALID_KEY)
        sig = parse_qs(urlsplit(url).query)["sig"][0]
        expires = parse_qs(urlsplit(url).query)["expires"][0]
        short = await storage.signed_url(VALID_KEY, expires_in=1)
        await asyncio.sleep(2.1)

        cases = {
            "changed_sig": with_query(url, sig=("0" if sig[0] != "0" else "1") + sig[1:]),
            "changed_expires": with_query(url, expires=str(int(expires) + 1)),
            "expired": request_target(short),
            "other_key": request_target(url).replace(VALID_KEY, OTHER_KEY),
            "non_ascii_sig": with_query(url, sig="é"),
            "traversal": f"/v1/storage/..%2F..%2Fsecret.txt?expires={FAR_FUTURE}&sig={sig}",
        }
        messages = set()
        async with client_for(app) as c:
            for name, target in cases.items():
                response = await c.get(target)
                assert response.status_code == 403, name
                assert "TOP-SECRET" not in response.text, name
                error = response.json()["error"]
                assert error["code"] == "invalid_signature", name
                messages.add(error["message"])
        assert len(messages) == 1

    async def test_fr_c5_11_valid_signature_for_missing_object_is_404(self, tmp_path: Path) -> None:
        app = make_app(storage_local_root=tmp_path)
        url = await app.state.storage.signed_url(VALID_KEY)
        async with client_for(app) as c:
            response = await c.get(request_target(url))
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"

    async def test_fr_c5_12_route_exists_only_for_the_local_backend(self, tmp_path: Path) -> None:
        local_app = make_app(storage_local_root=tmp_path)
        assert "/v1/storage/{key}" in local_app.openapi()["paths"]

        s3_app = make_app(storage_backend="s3", s3_bucket="b")
        assert "/v1/storage/{key}" not in s3_app.openapi()["paths"]
        async with client_for(s3_app) as c:
            response = await c.get(f"/v1/storage/{VALID_KEY}?expires={FAR_FUTURE}&sig=abc")
        assert response.status_code == 404

    async def test_fr_f1_signed_url_answers_byte_ranges_for_video(self, tmp_path: Path) -> None:
        app = make_app(storage_local_root=tmp_path)
        await app.state.storage.put(VALID_KEY, b"0123456789")
        target = request_target(await app.state.storage.signed_url(VALID_KEY))
        cases = {
            "bytes=0-1": (206, b"01", "bytes 0-1/10"),
            "bytes=8-": (206, b"89", "bytes 8-9/10"),
            "bytes=-3": (206, b"789", "bytes 7-9/10"),
            "bytes=5-99": (206, b"56789", "bytes 5-9/10"),
            "bytes=-99": (206, b"0123456789", "bytes 0-9/10"),
            "bytes=3-1": (200, b"0123456789", None),
            "bytes=0-1,4-5": (200, b"0123456789", None),
            "items=0-1": (200, b"0123456789", None),
        }
        async with client_for(app) as c:
            plain = await c.get(target)
            assert plain.headers["accept-ranges"] == "bytes"
            for spec, (status, body, content_range) in cases.items():
                response = await c.get(target, headers={"Range": spec})
                assert response.status_code == status, spec
                assert response.content == body, spec
                assert response.headers.get("content-range") == content_range, spec
            for spec in ("bytes=10-", "bytes=-0"):
                response = await c.get(target, headers={"Range": spec})
                assert response.status_code == 416, spec
                assert response.headers["content-range"] == "bytes */10", spec
                assert response.json()["error"]["code"] == "range_not_satisfiable", spec
            bad = await c.get(with_query(target, sig="0"), headers={"Range": "bytes=0-1"})
            assert bad.status_code == 403

    def test_fr_c5_13_no_mount_and_no_static_files(self) -> None:
        assert [r for r in main_app.routes if isinstance(r, Mount)] == []
        hits = [
            p.relative_to(API_ROOT).as_posix()
            for p in (API_ROOT / "app").rglob("*.py")
            if "StaticFiles" in p.read_text(encoding="utf-8")
        ]
        assert hits == []
