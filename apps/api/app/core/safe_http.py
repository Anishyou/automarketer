"""SafeHttpClient: the only outbound HTTP client (FR-B2, NFR-S3).

Every hop is parsed, scheme-checked, resolved and vetted (all addresses public), then pinned to
the vetted IP so DNS rebinding cannot swap it before the connect.
"""

import asyncio
import ipaddress
import socket
import time
import zlib
from collections import defaultdict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address
from typing import Any

import httpx
import structlog
from opentelemetry.trace import SpanKind

from app.core import tracing
from app.core.errors import AppError

log = structlog.get_logger()

MAX_REDIRECTS = 5
DEFAULT_TIMEOUT = 10.0
DEFAULT_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_MIN_HOST_INTERVAL = 1.0
USER_AGENT = "AutoMarketerBot/1.0"

Resolver = Callable[[str, int], Awaitable[list[str]]]
# For in-process fake servers (FakeAggregator): nothing else in app/ imports httpx.
MockTransport = httpx.MockTransport
Request = httpx.Request
Response = httpx.Response

REDIRECT_STATUSES = {301, 302, 303, 307, 308}
NAT64 = ipaddress.ip_network("64:ff9b::/96")
# Deprecated forms Python still calls global: IPv4-compatible, IPv4-translated, site-local.
LEGACY_V6 = tuple(ipaddress.ip_network(n) for n in ("::/96", "::ffff:0:0:0/96", "fec0::/10"))
# Only these codings are decoded, with a bounded zlib stream (wbits 47 reads gzip and zlib).
ZLIB_CODINGS = {"gzip", "x-gzip", "deflate"}

# code -> (status, message); messages name the host only, never the IP, path, query or body.
_ERRORS = {
    "invalid_url": (422, "Cannot fetch '{host}': the URL is not valid"),
    "blocked_scheme": (422, "Cannot fetch '{host}': only http and https URLs are allowed"),
    "blocked_address": (422, "Cannot fetch '{host}': it resolves to a non-public address"),
    "dns_error": (502, "Cannot fetch '{host}': the host name did not resolve"),
    "connection": (502, "Cannot fetch '{host}': the connection failed"),
    "timeout": (502, "Cannot fetch '{host}': the request timed out"),
    "too_many_redirects": (502, "Cannot fetch '{host}': more than 5 redirects"),
    "too_large": (502, "Cannot fetch '{host}': the response is larger than allowed"),
}


class FetchError(AppError):
    def __init__(self, code: str, host: str) -> None:
        status, message = _ERRORS[code]
        super().__init__(code, status, message.format(host=host), {"host": host})


@dataclass(frozen=True)
class FetchResponse:
    url: str
    status: int
    headers: httpx.Headers
    content: bytes


def is_public_ip(ip: IPv4Address | IPv6Address) -> bool:
    if isinstance(ip, IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip in NAT64:
            ip = IPv4Address(int(ip) & 0xFFFFFFFF)
        elif any(ip in net for net in LEGACY_V6):
            return False
    return ip.is_global and not ip.is_multicast


async def _getaddrinfo(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def _parse(url: str, base: httpx.URL | None = None) -> tuple[httpx.URL, str]:
    """Returns the URL and its (IDNA, lowercase) host; raises for a bad URL or scheme."""
    try:
        parsed = base.join(url) if base is not None else httpx.URL(url)
    except httpx.InvalidURL:
        raise FetchError("invalid_url", "") from None
    host = parsed.raw_host.decode("ascii").lower()
    if parsed.scheme not in ("http", "https"):
        raise FetchError("blocked_scheme", host)
    if not host:
        raise FetchError("invalid_url", host)
    return parsed, host


class SafeHttpClient:
    def __init__(
        self,
        *,
        resolver: Resolver | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_bytes: int = DEFAULT_MAX_BYTES,
        min_host_interval: float = DEFAULT_MIN_HOST_INTERVAL,
    ) -> None:
        self._resolve = resolver or _getaddrinfo
        self._timeout = timeout
        self._max_bytes = max_bytes
        self._interval = min_host_interval
        # trust_env=False: an HTTP(S)_PROXY from the env would bypass the pinned IP.
        self._client = httpx.AsyncClient(
            transport=transport, follow_redirects=False, trust_env=False, timeout=timeout
        )
        # shortcut: per client instance, not shared across workers; move to Postgres if crawls run in parallel  # noqa: E501
        self._host_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._host_last: dict[str, float] = {}

    async def __aenter__(self) -> "SafeHttpClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        max_bytes: int | None = None,
        follow_redirects: bool = True,
    ) -> FetchResponse:
        cap = self._max_bytes if max_bytes is None else max_bytes
        return await self._fetch("GET", url, headers, cap, follow=follow_redirects)

    async def post(
        self,
        url: str,
        *,
        json: Any,
        headers: Mapping[str, str] | None = None,
        max_bytes: int | None = None,
        read_body: bool = True,
    ) -> FetchResponse:
        """A JSON POST on the same guarded path; never follows a redirect (a 3xx is returned),
        so credential headers never reach another host. `json` as bytes is sent as it is, for a
        body whose signature is in the headers. `read_body=False`: returns once the status is
        known."""
        cap = self._max_bytes if max_bytes is None else max_bytes
        return await self._fetch(
            "POST", url, headers, cap if read_body else None, follow=False, json=json
        )

    async def delete(
        self,
        url: str,
        *,
        json: Any,
        headers: Mapping[str, str] | None = None,
        max_bytes: int | None = None,
    ) -> FetchResponse:
        """A JSON DELETE on the same guarded path as post(); never follows a redirect."""
        cap = self._max_bytes if max_bytes is None else max_bytes
        return await self._fetch("DELETE", url, headers, cap, follow=False, json=json)

    async def head(self, url: str, *, headers: Mapping[str, str] | None = None) -> FetchResponse:
        """A HEAD on the same guarded path as get(); no body is read."""
        return await self._fetch("HEAD", url, headers, None)

    async def _fetch(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,
        cap: int | None,
        *,
        follow: bool = True,
        json: Any = None,
    ) -> FetchResponse:
        """Sends `method`, following redirects (when `follow`) with every hop vetted; reads the
        body when `cap`."""
        started = time.monotonic()
        target, host = _parse(url)
        with tracing.span(
            method, SpanKind.CLIENT, http__request__method=method, server__address=host
        ) as current:
            response = await self._follow(method, target, host, headers, cap, follow, json, started)
            current.set_attribute("http.response.status_code", response.status)
            return response

    async def _follow(
        self,
        method: str,
        target: httpx.URL,
        host: str,
        headers: Mapping[str, str] | None,
        cap: int | None,
        follow: bool,
        json: Any,
        started: float,
    ) -> FetchResponse:
        redirects = 0
        try:
            async with asyncio.timeout(self._timeout):
                while True:
                    response = await self._send(method, target, host, headers, json)
                    location = response.headers.get("location")
                    redirect = response.status_code in REDIRECT_STATUSES
                    if not follow or not redirect or location is None:
                        break
                    await response.aclose()
                    if redirects == MAX_REDIRECTS:
                        raise FetchError("too_many_redirects", host)
                    redirects += 1
                    target, host = _parse(location, base=target)
                if cap is None:
                    await response.aclose()
                    content = b""
                else:
                    content = await _read(response, cap, host)
        except (TimeoutError, httpx.TimeoutException):
            raise FetchError("timeout", host) from None
        except httpx.TransportError:
            raise FetchError("connection", host) from None
        log.info(
            "http_fetch",
            host=host,
            status=response.status_code,
            bytes=len(content),
            redirects=redirects,
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        return FetchResponse(str(target), response.status_code, response.headers, content)

    async def _send(
        self,
        method: str,
        url: httpx.URL,
        host: str,
        headers: Mapping[str, str] | None,
        json: Any = None,
    ) -> httpx.Response:
        ip = await self._vet(host, url.port or (443 if url.scheme == "https" else 80))
        await self._wait_turn(host)
        sent = httpx.Headers({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"})
        sent.update(headers or {})
        sent["Host"] = url.netloc.decode("ascii")
        # No cookie jar: pinned requests key cookies by IP, which would leak them across sites.
        self._client.cookies.clear()
        request = self._client.build_request(
            method,
            url.copy_with(host=ip),
            headers=sent,
            json=None if isinstance(json, bytes) else json,
            content=json if isinstance(json, bytes) else None,
            extensions={"sni_hostname": host} if url.scheme == "https" else {},
        )
        return await self._client.send(request, stream=True)

    async def _vet(self, host: str, port: int) -> str:
        """Returns the IP to connect to; every address the host has must be public."""
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                addresses = [ipaddress.ip_address(a) for a in await self._resolve(host, port)]
            except socket.gaierror:
                raise FetchError("dns_error", host) from None
            except UnicodeError:  # the IDNA encode in getaddrinfo: an empty or over-63-char label
                raise FetchError("invalid_url", host) from None
        if not addresses:
            raise FetchError("dns_error", host)
        if not all(is_public_ip(a) for a in addresses):
            log.warning("ssrf_blocked", host=host, reason="address")
            raise FetchError("blocked_address", host)
        return str(addresses[0])

    async def _wait_turn(self, host: str) -> None:
        """Starts requests to one host at least min_host_interval apart, concurrent calls too."""
        async with self._host_locks[host]:
            last = self._host_last.get(host)
            if last is not None:
                await asyncio.sleep(max(0.0, last + self._interval - time.monotonic()))
            self._host_last[host] = time.monotonic()


async def _read(response: httpx.Response, cap: int, host: str) -> bytes:
    """Reads at most cap decoded bytes; the decoder never inflates past the cap (gzip bombs)."""
    try:
        length = response.headers.get("content-length", "")
        if length.isascii() and length.isdigit() and int(length) > cap:
            raise FetchError("too_large", host)
        coding = response.headers.get("content-encoding", "identity").strip().lower()
        if coding not in ZLIB_CODINGS and coding != "identity":
            raise FetchError("too_large", host)  # stacked or unrequested codings: no bounded decode
        if response.is_stream_consumed:
            # Built in memory (a MockTransport content=...), so not from the network and decoded.
            if len(response.content) > cap:
                raise FetchError("too_large", host)
            return response.content
        decoder = zlib.decompressobj(47) if coding in ZLIB_CODINGS else None
        chunks: list[bytes] = []
        size = raw = 0
        async for chunk in response.aiter_raw():
            raw += len(chunk)
            if raw > cap:
                raise FetchError("too_large", host)
            while chunk:
                if decoder is None:
                    piece, chunk = chunk, b""
                else:
                    piece = decoder.decompress(chunk, cap - size + 1)
                    chunk = decoder.unconsumed_tail
                size += len(piece)
                if size > cap:
                    raise FetchError("too_large", host)
                chunks.append(piece)
        if decoder is not None:
            piece = decoder.flush(cap - size + 1)
            if size + len(piece) > cap:
                raise FetchError("too_large", host)
            chunks.append(piece)
        return b"".join(chunks)
    except zlib.error:
        raise FetchError("connection", host) from None
    finally:
        await response.aclose()
