"""The shared fixture site for crawler tests: pages per (host, path), a fake resolver and a
recording transport. No test touches the network (requests are pinned to the vetted IP, so the
site tells hosts apart by the Host header)."""

import asyncio
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.safe_http import SafeHttpClient

PUB = "93.184.216.34"
HTML = "text/html; charset=utf-8"


@dataclass
class Req:
    method: str
    host: str
    path: str  # path plus query
    url: str
    headers: httpx.Headers
    at: float


@dataclass
class Page:
    status: int = 200
    content_type: str = HTML
    body: bytes = b""
    delay: float = 0.0
    location: str | None = None


def html(*hrefs: str, title: str = "page") -> bytes:
    links = "".join(f'<a href="{h}">link</a>' for h in hrefs)
    return f"<html><head><title>{title}</title></head><body>{links}</body></html>".encode()


def urlset(*locs: str) -> bytes:
    body = "".join(f"<url><loc>{u}</loc></url>" for u in locs)
    return f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>'.encode()


def sitemapindex(*locs: str) -> bytes:
    body = "".join(f"<sitemap><loc>{u}</loc></sitemap>" for u in locs)
    return f'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</sitemapindex>'.encode()


@dataclass
class Site:
    pages: dict[tuple[str, str], Page] = field(default_factory=dict)
    requests: list[Req] = field(default_factory=list)
    unresolvable: set[str] = field(default_factory=set)
    on_request: Callable[[Req], Awaitable[None]] | None = None

    def add(
        self,
        path: str,
        body: bytes = b"",
        *,
        host: str = "example.com",
        status: int = 200,
        content_type: str = HTML,
        delay: float = 0.0,
        location: str | None = None,
    ) -> "Site":
        self.pages[(host, path)] = Page(status, content_type, body, delay, location)
        return self

    def add_html(self, path: str, *hrefs: str, host: str = "example.com") -> "Site":
        return self.add(path, html(*hrefs, title=path), host=host)

    def robots(self, text: str, *, host: str = "example.com", status: int = 200) -> "Site":
        return self.add(
            "/robots.txt", text.encode(), host=host, status=status, content_type="text/plain"
        )

    def paths(self, host: str | None = None) -> list[str]:
        return [r.path for r in self.requests if host is None or r.host == host]

    def page_requests(self) -> list[Req]:
        return [r for r in self.requests if r.path not in ("/robots.txt", "/sitemap.xml")]

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"].split(":")[0].lower()
        path = request.url.raw_path.decode()
        req = Req(request.method, host, path, str(request.url), request.headers, time.monotonic())
        self.requests.append(req)
        if self.on_request is not None:
            await self.on_request(req)
        page = self.pages.get((host, path))
        if page is None:
            page = Page(404, HTML, html(f"/hidden-from-404{path}"))
            if path == "/robots.txt":
                page = Page(404, "text/plain", b"")
        if page.delay:
            await asyncio.sleep(page.delay)
        headers = {"content-type": page.content_type}
        if page.location:
            headers["location"] = page.location
        return httpx.Response(page.status, headers=headers, content=page.body)

    async def resolve(self, host: str, port: int) -> list[str]:
        if host in self.unresolvable:
            raise socket.gaierror(f"no such host {host}")
        return [PUB]

    def client(self, **kwargs: Any) -> SafeHttpClient:
        kwargs.setdefault("min_host_interval", 0)
        return SafeHttpClient(
            resolver=self.resolve, transport=httpx.MockTransport(self._handle), **kwargs
        )


def default_site() -> Site:
    """example.com: a home page with three nav pages, one deeper page, and a sitemap."""
    site = Site()
    site.add_html("/", "/about", "/menu", "/contact#team", "https://other.com/x")
    site.add_html("/about", "/team")
    site.add_html("/menu")
    site.add_html("/contact")
    site.add_html("/team")
    site.add_html("/blog/1")
    site.add("/sitemap.xml", urlset("https://example.com/blog/1"), content_type="application/xml")
    return site


def many_pages_site(count: int = 30) -> Site:
    """example.com whose home page links to `count` pages /p1../p<count>."""
    site = Site()
    site.add_html("/", *(f"/p{i}" for i in range(1, count + 1)))
    for i in range(1, count + 1):
        site.add_html(f"/p{i}")
    return site
