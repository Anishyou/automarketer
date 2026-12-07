import ast
import asyncio
import gzip
import importlib
import ipaddress
import json
import socket
import time
import tracemalloc
import zlib
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import structlog

PUB = "93.184.216.34"
API_ROOT = Path(__file__).resolve().parents[2]
CLAUDE_MD = Path(__file__).resolve().parents[4] / "CLAUDE.md"


def sh() -> Any:
    return importlib.import_module("app.core.safe_http")


class Rec:
    """MockTransport handler that records requests and their arrival times."""

    def __init__(self, responder: Callable[[httpx.Request], Any] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.times: list[float] = []
        self.responder = responder or (lambda r: httpx.Response(200, content=b"ok"))

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.times.append(time.monotonic())
        out = self.responder(request)
        if isinstance(out, Awaitable):
            out = await out
        assert isinstance(out, httpx.Response)
        return out


class Resolve:
    """Fake resolver: host -> list of IP strings; unknown hosts raise gaierror."""

    def __init__(self, table: dict[str, list[str]] | None = None) -> None:
        self.table = table if table is not None else {}
        self.calls: list[tuple[str, int]] = []

    async def __call__(self, host: str, port: int) -> list[str]:
        self.calls.append((host, port))
        if host not in self.table:
            raise socket.gaierror(f"no such host {host}")
        return self.table[host]


def client(rec: Rec, resolve: Resolve | None = None, **kwargs: Any) -> Any:
    kwargs.setdefault("min_host_interval", 0)
    return sh().SafeHttpClient(
        resolver=resolve or Resolve({"example.com": [PUB]}),
        transport=httpx.MockTransport(rec),
        **kwargs,
    )


async def expect_error(coro: Awaitable[Any], code: str, status: int) -> Any:
    with pytest.raises(sh().FetchError) as exc:
        await coro
    assert exc.value.code == code
    assert exc.value.status == status
    return exc.value


def log_lines(out: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for raw in out.splitlines():
        try:
            parsed = json.loads(raw)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            lines.append(parsed)
    return lines


@pytest.fixture
def json_logging() -> Iterator[None]:
    importlib.import_module("app.core.logging").configure_logging("INFO")
    yield
    structlog.reset_defaults()


NOT_PUBLIC = [
    # IPv4
    "127.0.0.1",
    "10.0.0.1",
    "172.16.0.1",
    "192.168.1.1",
    "169.254.169.254",
    "100.64.0.1",
    "0.0.0.0",  # noqa: S104
    "255.255.255.255",
    "224.0.0.1",
    "239.255.255.250",
    "198.18.0.1",
    "203.0.113.5",
    # IPv6
    "::1",
    "::",
    "fe80::1",
    "fc00::1",
    "fd00:ec2::254",
    "ff02::1",
    # wrapped IPv4
    "::ffff:127.0.0.1",
    "::ffff:10.0.0.1",
    "::ffff:169.254.169.254",
    "64:ff9b::7f00:1",
    "64:ff9b::a9fe:a9fe",
    # deprecated IPv6 forms Python calls global
    "::7f00:1",
    "::ffff:0:7f00:1",
    "fec0::1",
]
PUBLIC = [
    "93.184.216.34",
    "8.8.8.8",
    "2606:4700::1111",
    "::ffff:93.184.216.34",
    "64:ff9b::5db8:d822",
]


class TestFR_B2:
    async def test_fr_e5_head_sends_head_without_body_and_logs(
        self, json_logging: None, capsys: pytest.CaptureFixture[str]
    ) -> None:
        rec = Rec(lambda r: httpx.Response(200, content=b"body"))
        async with client(rec) as c:
            res = await c.head("https://example.com/x")
        assert rec.requests[0].method == "HEAD"
        assert (res.status, res.content) == (200, b"")
        out = capsys.readouterr().out
        assert [ln for ln in log_lines(out) if ln.get("event") == "http_fetch"]

    async def test_fr_e5_head_follows_redirect_to_a_public_host(self) -> None:
        def responder(r: httpx.Request) -> httpx.Response:
            if r.url.path == "/":
                return httpx.Response(301, headers={"location": "https://other.com/ok"})
            return httpx.Response(200)

        resolve = Resolve({"example.com": [PUB], "other.com": [PUB]})
        rec = Rec(responder)
        async with client(rec, resolve) as c:
            res = await c.head("https://example.com/")
        assert res.status == 200
        assert [r.method for r in rec.requests] == ["HEAD", "HEAD"]
        assert "other.com" in [h for h, _ in resolve.calls]

    async def test_fr_e5_head_revets_a_redirect_target(self) -> None:
        def responder(r: httpx.Request) -> httpx.Response:
            return httpx.Response(301, headers={"location": "https://other.com/"})

        resolve = Resolve({"example.com": [PUB], "other.com": ["10.0.0.1"]})
        rec = Rec(responder)
        async with client(rec, resolve) as c:
            await expect_error(c.head("https://example.com/"), "blocked_address", 422)
        assert len(rec.requests) == 1

    async def test_fr_e5_head_refuses_private_ip(self) -> None:
        rec = Rec()
        async with client(rec, Resolve({"example.com": ["10.0.0.1"]})) as c:
            await expect_error(c.head("https://example.com/"), "blocked_address", 422)
        assert rec.requests == []

    @pytest.mark.parametrize("ip", NOT_PUBLIC)
    def test_fr_b2_1_rejects_private_ip(self, ip: str) -> None:
        assert sh().is_public_ip(ipaddress.ip_address(ip)) is False

    @pytest.mark.parametrize("ip", PUBLIC)
    def test_fr_b2_1_accepts_public_ip(self, ip: str) -> None:
        assert sh().is_public_ip(ipaddress.ip_address(ip)) is True

    @pytest.mark.parametrize(
        "answer", [["127.0.0.1"], ["169.254.169.254"], ["::1"], [PUB, "10.0.0.1"]]
    )
    async def test_fr_b2_2_blocks_resolved_address(self, answer: list[str]) -> None:
        rec = Rec()
        async with client(rec, Resolve({"example.com": answer})) as c:
            err = await expect_error(c.get("http://example.com/"), "blocked_address", 422)
        assert rec.requests == []
        assert "example.com" in err.message
        assert err.details == {"host": "example.com"}
        for ip in answer:
            assert ip not in err.message

    @pytest.mark.parametrize(
        "url",
        ["http://127.0.0.1/", "http://[::1]/", "http://169.254.169.254/latest/meta-data/"],
    )
    async def test_fr_b2_2_blocks_ip_literal(self, url: str) -> None:
        rec = Rec()
        async with client(rec) as c:
            await expect_error(c.get(url), "blocked_address", 422)
        assert rec.requests == []

    @pytest.mark.parametrize(
        "url", ["file:///etc/passwd", "ftp://example.com/", "gopher://example.com/"]
    )
    async def test_fr_b2_3_blocks_scheme(self, url: str) -> None:
        rec = Rec()
        resolve = Resolve({"example.com": [PUB]})
        async with client(rec, resolve) as c:
            await expect_error(c.get(url), "blocked_scheme", 422)
        assert rec.requests == []
        assert resolve.calls == []

    async def test_fr_b2_3_empty_host_is_invalid_url(self) -> None:
        rec = Rec()
        async with client(rec) as c:
            await expect_error(c.get("http://"), "invalid_url", 422)
        assert rec.requests == []

    async def test_fr_b2_4_pins_checked_ip(self) -> None:
        rec = Rec()
        resolve = Resolve({"example.com": [PUB, "8.8.8.8"]})
        async with client(rec, resolve) as c:
            res = await c.get("https://example.com/a/b?q=1")
        req = rec.requests[0]
        assert req.url.host == PUB
        assert req.headers["host"] == "example.com"
        sni = req.extensions["sni_hostname"]
        assert (sni.decode() if isinstance(sni, bytes) else sni) == "example.com"
        assert res.url == "https://example.com/a/b?q=1"
        assert resolve.calls == [("example.com", 443)]

    async def test_fr_b2_4_http_keeps_port_in_host_header(self) -> None:
        rec = Rec()
        resolve = Resolve({"example.com": [PUB]})
        async with client(rec, resolve) as c:
            res = await c.get("http://example.com:8080/x")
        req = rec.requests[0]
        assert req.url.host == PUB
        assert req.headers["host"] == "example.com:8080"
        assert res.url == "http://example.com:8080/x"
        assert resolve.calls == [("example.com", 8080)]

    async def test_fr_b2_4_ipv6_answer_is_bracketed(self) -> None:
        rec = Rec()
        async with client(rec, Resolve({"example.com": ["2606:4700::1111"]})) as c:
            res = await c.get("https://example.com/")
        assert "[2606:4700::1111]" in str(rec.requests[0].url)
        assert rec.requests[0].headers["host"] == "example.com"
        assert res.url == "https://example.com/"

    async def test_fr_b2_5_rejects_redirect_to_private_ip(self) -> None:
        rec = Rec(lambda r: httpx.Response(302, headers={"Location": "http://internal.test/"}))
        resolve = Resolve({"a.test": [PUB], "internal.test": ["10.0.0.5"]})
        async with client(rec, resolve) as c:
            err = await expect_error(c.get("http://a.test/"), "blocked_address", 422)
        assert len(rec.requests) == 1
        assert "10.0.0.5" not in err.message

    async def test_fr_b2_5_rejects_redirect_to_file_scheme(self) -> None:
        rec = Rec(lambda r: httpx.Response(302, headers={"Location": "file:///etc/passwd"}))
        async with client(rec, Resolve({"a.test": [PUB]})) as c:
            await expect_error(c.get("http://a.test/"), "blocked_scheme", 422)
        assert len(rec.requests) == 1

    async def test_fr_b2_6_default_resolver_blocks_localhost(self) -> None:
        rec = Rec()
        async with sh().SafeHttpClient(transport=httpx.MockTransport(rec)) as c:
            await expect_error(c.get("http://localhost/"), "blocked_address", 422)
        assert rec.requests == []


def redirect_chain(n: int) -> Callable[[httpx.Request], httpx.Response]:
    def respond(request: httpx.Request) -> httpx.Response:
        i = int(request.url.path.removeprefix("/s") or 0)
        if i < n:
            return httpx.Response(302, headers={"Location": f"/s{i + 1}"})
        return httpx.Response(200, content=b"done")

    return respond


def body(content: Any, **headers: str) -> Callable[[httpx.Request], httpx.Response]:
    return lambda r: httpx.Response(200, content=content, headers=headers)


def wire(content: bytes, **headers: str) -> Callable[[httpx.Request], httpx.Response]:
    """A body httpx has not read or decoded yet, as from a real connection."""
    return lambda r: httpx.Response(200, headers=headers, stream=httpx.ByteStream(content))


class TestNFR_S3:
    def test_nfr_s3_1_exports(self) -> None:
        m = sh()
        assert m.MAX_REDIRECTS == 5
        assert m.DEFAULT_TIMEOUT == 10.0
        assert m.DEFAULT_MAX_BYTES == 2 * 1024 * 1024
        assert m.DEFAULT_MIN_HOST_INTERVAL == 1.0
        assert m.USER_AGENT == "AutoMarketerBot/1.0"
        assert issubclass(m.FetchError, importlib.import_module("app.core.errors").AppError)

    async def test_nfr_s3_7_redirect_limit(self) -> None:
        rec = Rec(redirect_chain(5))
        async with client(rec) as c:
            res = await c.get("http://example.com/s0")
        assert res.status == 200
        assert res.url == "http://example.com/s5"
        assert res.content == b"done"
        assert len(rec.requests) == 6
        # relative Location resolves against the hostname URL, then is pinned again
        assert all(r.headers["host"] == "example.com" for r in rec.requests)
        assert all(r.url.host == PUB for r in rec.requests)

    async def test_nfr_s3_7_too_many_redirects(self) -> None:
        rec = Rec(redirect_chain(6))
        async with client(rec) as c:
            await expect_error(c.get("http://example.com/s0"), "too_many_redirects", 502)
        assert len(rec.requests) == 6

    @pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
    async def test_nfr_s3_7_follows_redirect_statuses_as_get(self, status: int) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/":
                return httpx.Response(status, headers={"Location": "/next"})
            return httpx.Response(200, content=b"end")

        rec = Rec(respond)
        async with client(rec) as c:
            res = await c.get("http://example.com/")
        assert res.status == 200
        assert [r.method for r in rec.requests] == ["GET", "GET"]

    async def test_nfr_s3_7_redirect_without_location_is_returned(self) -> None:
        rec = Rec(lambda r: httpx.Response(302))
        async with client(rec) as c:
            res = await c.get("http://example.com/")
        assert res.status == 302
        assert len(rec.requests) == 1

    async def test_nfr_s3_7_redirect_to_other_host_uses_that_host(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.headers["host"] == "a.test":
                return httpx.Response(302, headers={"Location": "https://b.test/y"})
            return httpx.Response(200, content=b"b")

        rec = Rec(respond)
        resolve = Resolve({"a.test": [PUB], "b.test": ["8.8.8.8"]})
        async with client(rec, resolve) as c:
            res = await c.get("http://a.test/x")
        assert res.url == "https://b.test/y"
        assert rec.requests[1].url.host == "8.8.8.8"
        assert rec.requests[1].headers["host"] == "b.test"
        assert resolve.calls == [("a.test", 80), ("b.test", 443)]

    async def test_nfr_s3_8_content_length_over_cap(self) -> None:
        class Bomb(httpx.AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                raise AssertionError("body was read despite Content-Length over the cap")
                yield b""

        rec = Rec(lambda r: httpx.Response(200, headers={"Content-Length": "5000"}, stream=Bomb()))
        async with client(rec, max_bytes=1000) as c:
            await expect_error(c.get("http://example.com/"), "too_large", 502)

    async def test_nfr_s3_8_chunked_over_cap(self) -> None:
        async def chunks() -> AsyncIterator[bytes]:
            for _ in range(5):
                yield b"x" * 1000

        rec = Rec(body(chunks()))
        async with client(rec, max_bytes=1000) as c:
            await expect_error(c.get("http://example.com/"), "too_large", 502)
        assert "content-length" not in rec.requests[0].headers

    async def test_nfr_s3_8_gzip_bomb_too_large(self) -> None:
        packed = gzip.compress(b"a" * 100_000)
        assert len(packed) < 1000
        rec = Rec(body(packed, **{"Content-Encoding": "gzip"}))
        async with client(rec, max_bytes=1000) as c:
            await expect_error(c.get("http://example.com/"), "too_large", 502)

    async def test_nfr_s3_8_bomb_never_inflates_past_cap(self) -> None:
        packer = zlib.compressobj(9, zlib.DEFLATED, 31)
        zeros = bytes(1024 * 1024)
        inner = b"".join(packer.compress(zeros) for _ in range(256)) + packer.flush()
        single = inner  # 256 MiB of zeros, about 250 KB on the wire
        stacked = gzip.compress(inner)  # a few KB on the wire
        cases = [(single, "gzip", 1_000_000), (stacked, "gzip, gzip", 1_000_000)]
        for packed, coding, cap in cases:
            rec = Rec(wire(packed, **{"Content-Encoding": coding}))
            tracemalloc.start()
            try:
                async with client(rec, max_bytes=cap) as c:
                    await expect_error(c.get("http://example.com/"), "too_large", 502)
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
            assert peak < 20 * 1024 * 1024, (coding, peak)

    async def test_nfr_s3_8_deflate_decoded_and_corrupt_body_is_connection(self) -> None:
        rec = Rec(wire(zlib.compress(b"hello"), **{"Content-Encoding": "deflate"}))
        async with client(rec) as c:
            res = await c.get("http://example.com/")
        assert res.content == b"hello"
        assert rec.requests[0].headers["accept-encoding"] == "gzip, deflate"
        rec = Rec(wire(b"not gzip", **{"Content-Encoding": "gzip"}))
        async with client(rec) as c:
            err = await expect_error(c.get("http://example.com/"), "connection", 502)
        assert err.__cause__ is None

    async def test_nfr_s3_cookies_not_kept_between_requests(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, headers={"Set-Cookie": "sid=a-site-session"})

        rec = Rec(respond)
        resolve = Resolve({"a.test": [PUB], "b.test": [PUB]})
        async with client(rec, resolve) as c:
            await c.get("http://a.test/")
            await c.get("http://b.test/")
        assert "cookie" not in rec.requests[1].headers

    async def test_nfr_s3_8_exact_cap_succeeds(self) -> None:
        rec = Rec(body(b"x" * 1000))
        async with client(rec, max_bytes=1000) as c:
            res = await c.get("http://example.com/")
        assert res.status == 200
        assert len(res.content) == 1000

    async def test_nfr_s3_8_per_call_max_bytes_overrides(self) -> None:
        rec = Rec(body(b"x" * 5000))
        async with client(rec, max_bytes=1000) as c:
            res = await c.get("http://example.com/", max_bytes=10_000)
        assert len(res.content) == 5000
        async with client(rec, max_bytes=10_000) as c:
            await expect_error(c.get("http://example.com/", max_bytes=1000), "too_large", 502)

    async def test_nfr_s3_9_timeout(self) -> None:
        async def slow(request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(1)
            return httpx.Response(200)

        rec = Rec(slow)
        start = time.monotonic()
        async with client(rec, timeout=0.2) as c:
            await expect_error(c.get("http://example.com/"), "timeout", 502)
        assert time.monotonic() - start < 1

    async def test_nfr_s3_9_httpx_timeout_maps_to_timeout(self) -> None:
        def boom(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("slow", request=request)

        async with client(Rec(boom)) as c:
            await expect_error(c.get("http://example.com/"), "timeout", 502)

    async def test_nfr_s3_9_connect_error_and_no_leaks(self) -> None:
        def boom(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"cannot reach {request.url}")

        async with client(Rec(boom)) as c:
            err = await expect_error(c.get("http://example.com/p?token=s3cr3t"), "connection", 502)
        assert PUB not in err.message and PUB not in str(err)
        assert "s3cr3t" not in err.message and "s3cr3t" not in str(err)
        assert "example.com" in err.message
        assert err.__cause__ is None
        assert err.__suppress_context__ is True

    async def test_nfr_s3_9_dns_errors(self) -> None:
        async with client(Rec(), Resolve({})) as c:
            err = await expect_error(c.get("http://nope.test/?token=s3cr3t"), "dns_error", 502)
        assert "s3cr3t" not in err.message
        async with client(Rec(), Resolve({"empty.test": []})) as c:
            await expect_error(c.get("http://empty.test/"), "dns_error", 502)

    async def test_nfr_s3_10_per_host_rate_sequential(self) -> None:
        rec = Rec()
        async with client(rec, min_host_interval=0.2) as c:
            await c.get("http://example.com/1")
            await c.get("http://example.com/2")
        assert rec.times[1] - rec.times[0] >= 0.2 - 0.015

    async def test_nfr_s3_10_per_host_rate_concurrent(self) -> None:
        rec = Rec()
        async with client(rec, min_host_interval=0.2) as c:
            await asyncio.gather(c.get("http://example.com/1"), c.get("http://example.com/2"))
        assert len(rec.times) == 2
        assert abs(rec.times[1] - rec.times[0]) >= 0.2 - 0.015

    async def test_nfr_s3_10_other_hosts_do_not_wait(self) -> None:
        rec = Rec()
        resolve = Resolve({"a.test": [PUB], "b.test": ["8.8.8.8"]})
        async with client(rec, resolve, min_host_interval=0.2) as c:
            await c.get("http://a.test/")
            await c.get("http://b.test/")
        assert rec.times[1] - rec.times[0] < 0.1

    async def test_nfr_s3_11_non_2xx_returned_with_default_ua(self) -> None:
        rec = Rec(lambda r: httpx.Response(404, content=b"gone", headers={"X-Thing": "1"}))
        async with client(rec) as c:
            res = await c.get("http://example.com/missing")
        assert res.status == 404
        assert res.content == b"gone"
        assert res.headers["x-thing"] == "1"
        assert rec.requests[0].headers["user-agent"] == "AutoMarketerBot/1.0"

    async def test_nfr_s3_11_caller_user_agent_replaces_default(self) -> None:
        rec = Rec()
        async with client(rec) as c:
            await c.get("http://example.com/", headers={"User-Agent": "Mine/2"})
        assert rec.requests[0].headers.get_list("user-agent") == ["Mine/2"]

    async def test_nfr_s3_11_caller_headers_sent_on_every_hop(self) -> None:
        rec = Rec(redirect_chain(2))
        async with client(rec) as c:
            await c.get("http://example.com/s0", headers={"X-Trace": "t1"})
        assert [r.headers["x-trace"] for r in rec.requests] == ["t1", "t1", "t1"]

    async def test_nfr_s3_12_env_proxy_ignored(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HTTPS_PROXY", "http://10.0.0.1:3128")
        monkeypatch.setenv("HTTP_PROXY", "http://10.0.0.1:3128")
        built: list[dict[str, Any]] = []
        original = httpx.AsyncClient.__init__

        def spy(self: httpx.AsyncClient, *args: Any, **kwargs: Any) -> None:
            built.append(kwargs)
            original(self, *args, **kwargs)

        monkeypatch.setattr(httpx.AsyncClient, "__init__", spy)
        rec = Rec()
        async with client(rec) as c:
            await c.get("https://example.com/")
        assert rec.requests[0].url.host == PUB
        assert len(built) == 1
        assert built[0]["trust_env"] is False
        assert built[0]["follow_redirects"] is False

    async def test_nfr_s3_13_logs_http_fetch_without_secrets(
        self, json_logging: None, capsys: pytest.CaptureFixture[str]
    ) -> None:
        rec = Rec(body(b"hello"))
        async with client(rec) as c:
            await c.get("https://example.com/private/path?token=s3cr3t")
        out = capsys.readouterr()
        lines = [line for line in log_lines(out.out) if line.get("event") == "http_fetch"]
        assert len(lines) == 1
        line = lines[0]
        assert line["host"] == "example.com"
        assert line["status"] == 200
        assert line["bytes"] == 5
        assert line["redirects"] == 0
        assert isinstance(line["duration_ms"], int | float)
        for text in (out.out, out.err):
            for secret in ("/private/path", "s3cr3t", PUB):
                assert secret not in text

    async def test_nfr_s3_13_logs_ssrf_blocked_without_secrets(
        self, json_logging: None, capsys: pytest.CaptureFixture[str]
    ) -> None:
        async with client(Rec(), Resolve({"example.com": ["10.0.0.5"]})) as c:
            await expect_error(
                c.get("http://example.com/private/path?token=s3cr3t"), "blocked_address", 422
            )
        out = capsys.readouterr()
        lines = [line for line in log_lines(out.out) if line.get("event") == "ssrf_blocked"]
        assert len(lines) == 1
        assert lines[0]["host"] == "example.com"
        assert lines[0]["reason"] == "address"
        for text in (out.out, out.err):
            for secret in ("/private/path", "s3cr3t", "10.0.0.5"):
                assert secret not in text

    def test_nfr_s3_14_only_outbound_client(self) -> None:
        banned = {
            "httpx",
            "httpx2",
            "requests",
            "aiohttp",
            "urllib3",
            "urllib.request",
            "http.client",
        }
        app_dir = API_ROOT / "app"
        safe = app_dir / "core" / "safe_http.py"
        assert safe.is_file()
        offenders: list[str] = []
        for path in app_dir.rglob("*.py"):
            if path == safe:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
                for name in names:
                    if any(name == b or name.startswith(b + ".") for b in banned):
                        offenders.append(f"{path.relative_to(app_dir)}: {name}")
        assert offenders == []

    def test_nfr_s3_15_claude_md_documents_client(self) -> None:
        if not CLAUDE_MD.is_file():
            pytest.skip("CLAUDE.md not available in this environment")
        text = CLAUDE_MD.read_text(encoding="utf-8")
        paths = text.split("## Important paths", 1)[1].split("\n## ", 1)[0]
        conventions = text.split("## Conventions", 1)[1].split("\n## ", 1)[0]
        assert "app/core/safe_http.py" in paths
        assert "SafeHttpClient" in paths
        assert "Outbound HTTP" in conventions
        assert "SafeHttpClient" in conventions


class TestFR_H8:
    # AC 4: post() and get(follow_redirects=False)
    async def test_fr_h8_4_post_sends_json_on_the_pinned_path(self) -> None:
        rec = Rec(lambda r: httpx.Response(200, json={"ok": True}))
        async with client(rec) as c:
            res = await c.post(
                "https://example.com/api/post",
                json={"post": "hi", "n": 1},
                headers={"Authorization": "Bearer test-api-key"},
            )
        [req] = rec.requests
        assert req.method == "POST"
        assert req.url.host == PUB
        assert req.headers["host"] == "example.com"
        assert req.headers["authorization"] == "Bearer test-api-key"
        assert req.headers["content-type"] == "application/json"
        assert json.loads(req.content) == {"post": "hi", "n": 1}
        assert (res.status, json.loads(res.content)) == (200, {"ok": True})

    async def test_fr_h8_4_post_refuses_a_private_ip(self) -> None:
        rec = Rec()
        async with client(rec, Resolve({"example.com": ["10.0.0.1"]})) as c:
            await expect_error(c.post("https://example.com/", json={}), "blocked_address", 422)
        assert rec.requests == []

    async def test_fr_h8_4_post_refuses_a_bad_scheme(self) -> None:
        rec = Rec()
        async with client(rec) as c:
            await expect_error(c.post("ftp://example.com/", json={}), "blocked_scheme", 422)
        assert rec.requests == []

    @pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
    async def test_fr_h8_4_post_never_follows_redirects(self, status: int) -> None:
        rec = Rec(lambda r: httpx.Response(status, headers={"Location": "https://other.com/x"}))
        resolve = Resolve({"example.com": [PUB], "other.com": [PUB]})
        async with client(rec, resolve) as c:
            res = await c.post("https://example.com/", json={"a": 1})
        assert res.status == status
        assert [r.headers["host"] for r in rec.requests] == ["example.com"]
        assert "other.com" not in [h for h, _ in resolve.calls]

    async def test_fr_h8_4_post_honours_max_bytes(self) -> None:
        rec = Rec(lambda r: httpx.Response(200, content=b"x" * 11))
        async with client(rec) as c:
            await expect_error(
                c.post("https://example.com/", json={}, max_bytes=10), "too_large", 502
            )

    async def test_fr_h8_4_get_without_following_returns_the_307(self) -> None:
        rec = Rec(lambda r: httpx.Response(307, headers={"Location": "https://other.com/x"}))
        resolve = Resolve({"example.com": [PUB], "other.com": [PUB]})
        async with client(rec, resolve) as c:
            res = await c.get("https://example.com/", follow_redirects=False)
        assert res.status == 307
        assert res.headers["location"] == "https://other.com/x"
        assert [r.headers["host"] for r in rec.requests] == ["example.com"]
        assert "other.com" not in [h for h, _ in resolve.calls]

    async def test_fr_h8_4_get_still_follows_by_default(self) -> None:
        def responder(r: httpx.Request) -> httpx.Response:
            if r.headers["host"] == "example.com":
                return httpx.Response(307, headers={"Location": "https://other.com/x"})
            return httpx.Response(200, content=b"there")

        resolve = Resolve({"example.com": [PUB], "other.com": [PUB]})
        rec = Rec(responder)
        async with client(rec, resolve) as c:
            res = await c.get("https://example.com/")
        assert (res.status, res.content) == (200, b"there")
        assert [r.headers["host"] for r in rec.requests] == ["example.com", "other.com"]


class TestFR_H6:
    # AC 10: delete()
    async def test_fr_h6_10_delete_sends_a_json_body(self) -> None:
        rec = Rec(lambda r: httpx.Response(200, json={"ok": True}))
        async with client(rec) as c:
            res = await c.delete(
                "https://example.com/api/post",
                json={"id": "x", "platforms": ["facebook"]},
                headers={"Authorization": "Bearer test-api-key"},
            )
        [req] = rec.requests
        assert req.method == "DELETE"
        assert req.url.host == PUB
        assert req.url.path == "/api/post"
        assert req.headers["host"] == "example.com"
        assert req.headers["authorization"] == "Bearer test-api-key"
        assert req.headers["content-type"] == "application/json"
        assert json.loads(req.content) == {"id": "x", "platforms": ["facebook"]}
        assert (res.status, json.loads(res.content)) == (200, {"ok": True})

    @pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
    async def test_fr_h6_10_delete_returns_a_redirect_without_following_it(
        self, status: int
    ) -> None:
        rec = Rec(lambda r: httpx.Response(status, headers={"Location": "https://other.com/x"}))
        resolve = Resolve({"example.com": [PUB], "other.com": [PUB]})
        async with client(rec, resolve) as c:
            res = await c.delete("https://example.com/", json={"a": 1})
        assert res.status == status
        assert [r.headers["host"] for r in rec.requests] == ["example.com"]
        assert "other.com" not in [h for h, _ in resolve.calls]

    async def test_fr_h6_10_delete_refuses_a_private_address(self) -> None:
        rec = Rec()
        async with client(rec, Resolve({"example.com": ["10.0.0.1"]})) as c:
            await expect_error(c.delete("https://example.com/", json={}), "blocked_address", 422)
        assert rec.requests == []

    async def test_fr_h6_10_delete_honours_max_bytes(self) -> None:
        rec = Rec(lambda r: httpx.Response(200, content=b"x" * 11))
        async with client(rec) as c:
            await expect_error(
                c.delete("https://example.com/", json={}, max_bytes=10), "too_large", 502
            )
