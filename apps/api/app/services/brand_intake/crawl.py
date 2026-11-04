"""The brand-intake crawler (FR-B1, NFR-C2) and its raw page store with the 30-day purge (FR-B8).

Same-site breadth-first crawl from the home page: home page links first, then sitemap URLs,
then deeper links. robots.txt is checked per origin (RFC 9309) and every request carries the
bot's user agent. All fetches go through SafeHttpClient.
"""

import asyncio
import codecs
import time
import uuid
from collections import Counter, deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import timedelta
from email.message import Message
from html.parser import HTMLParser
from typing import Any, cast
from urllib.parse import urldefrag, urljoin, urlsplit
from xml.parsers import expat

import tldextract
from sqlalchemy import CursorResult, delete, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.safe_http import FetchError, FetchResponse, SafeHttpClient
from app.domain.brands import CrawlPage, PageExtraction
from app.services.brand_intake.robots import Robots

MAX_PAGES = 15
MAX_SECONDS = 60.0  # NFR-P3
MAX_URL_LENGTH = 2048
MAX_SITEMAPS = 3
MAX_ORIGINS = 5  # distinct scheme://host:port per crawl, the start origin included
QUEUE_FACTOR = 10  # at most QUEUE_FACTOR * max_pages URLs are ever queued
MAX_HREFS_PER_PAGE = 1000
LINK_CHUNK = 64 * 1024  # characters of HTML parsed between deadline checks
MAX_HTML_EVENTS = 50_000  # parser callbacks per page; real markup averages ~10 bytes each
MAX_XML_DEPTH = 16  # a sitemap is 3 levels deep
MAX_XML_TOKEN = 4 * LINK_CHUNK  # bytes one sitemap tag or comment may span; expat buffers it
ROBOTS_MAX_BYTES = 512 * 1024
ROBOTS_AGENT = "AutoMarketerBot"
DISALLOW_ALL = "User-agent: *\nDisallow: /"
HTML_TYPES = {"text/html", "application/xhtml+xml"}
# codecs.lookup() names of the web text encodings a page may declare; all decode in linear time.
WEB_CHARSETS = {
    "utf-8", "utf-16", "utf-16-le", "utf-16-be", "ascii", "shift_jis", "euc_jp", "euc_kr",
    "gb18030", "gbk", "gb2312", "big5",
}  # fmt: skip
WEB_CHARSET_FAMILIES = ("iso8859-", "cp125", "koi8-")
RAW_PAGE_RETENTION = timedelta(days=30)

# The bundled Public Suffix List snapshot: no download and no disk cache.
_extract = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)


@dataclass(frozen=True)
class CrawledPage:
    url: str
    status_code: int
    content_type: str
    content: bytes


@dataclass
class CrawlResult:
    pages: list[CrawledPage]
    fetched: int  # page requests, whatever their outcome
    skipped: Counter[str] = field(default_factory=Counter)
    stopped: str = "done"  # done | page_limit | time_limit
    robots: dict[str, Robots] = field(default_factory=dict)  # parsed robots.txt per origin


class _OutOfTime(Exception):
    """No new fetch may start: the crawl's time budget is spent."""


def robots_disallowed(host: str) -> AppError:
    return AppError(
        "robots_disallowed", 422, f"Cannot crawl '{host}': its robots.txt does not allow it"
    )


def homepage_unavailable(host: str) -> AppError:
    return AppError(
        "homepage_unavailable",
        502,
        f"Cannot crawl '{host}': the home page did not return an HTML page",
    )


def site_of(host: str) -> str:
    """The registrable domain; the host itself for an IP or a host without a public suffix."""
    return _extract(host).top_domain_under_public_suffix or host


def absolute_url(base: str, href: str) -> str | None:
    """`href` resolved against `base`, without its fragment, if it is an http(s) URL of at most
    MAX_URL_LENGTH characters."""
    try:
        url = urldefrag(urljoin(base, href.strip())).url
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or len(url) > MAX_URL_LENGTH or not parts.hostname:
        return None
    return url


def _same_site(base: str, href: str, site: str) -> str | None:
    """`href` resolved against `base`, without its fragment, if it is an http(s) URL on `site`."""
    url = absolute_url(base, href)
    return url if url is not None and site_of(urlsplit(url).hostname or "") == site else None


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def media_type(content_type: str) -> str:
    return content_type.split(";")[0].strip().lower()


def _is_html(response: FetchResponse) -> bool:
    media = media_type(response.headers.get("content-type", ""))
    return response.status == 200 and media in HTML_TYPES


class _Hrefs(HTMLParser):
    """Collects <a href> values as HTML is fed in. Streaming, unlike a parsed tree, keeps a
    hostile page's memory and time bounded and lets link reading stop early."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []
        self.events = 0  # each callback costs Python time, so a page gets MAX_HTML_EVENTS

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.events += 1
        if tag == "a" and (href := dict(attrs).get("href")) is not None:
            self.found.append(href)

    def handle_endtag(self, tag: str) -> None:
        self.events += 1

    def handle_data(self, data: str) -> None:
        self.events += 1

    def handle_comment(self, data: str) -> None:
        self.events += 1

    def handle_decl(self, decl: str) -> None:
        self.events += 1

    def handle_pi(self, data: str) -> None:
        self.events += 1

    def unknown_decl(self, data: str) -> None:
        self.events += 1


def decode_html(content_type: str, content: bytes) -> str:
    """The page decoded with its Content-Type charset when that is a web text encoding, else
    UTF-8. The site picks the name, and some codecs are quadratic (punycode) or raise (idna)."""
    message = Message()
    message["content-type"] = content_type
    try:
        name = codecs.lookup(message.get_content_charset() or "utf-8").name
    except (LookupError, ValueError):  # ValueError: a NUL from RFC 2231 percent-decoding
        name = "utf-8"
    if name not in WEB_CHARSETS and not name.startswith(WEB_CHARSET_FAMILIES):
        name = "utf-8"
    return content.decode(name, "replace")


class _Locs:
    """A sitemap's root name (urlset or sitemapindex) and its <loc> values, read as the XML is
    fed in. Nothing else is kept, and a DTD is refused: sitemaps never need one, and its entities
    and attribute defaults expand far past the fetched bytes."""

    def __init__(self) -> None:
        self._parser = expat.ParserCreate()
        self._parser.StartDoctypeDeclHandler = _refuse_dtd
        self._parser.EntityDeclHandler = _refuse_dtd
        self._parser.StartElementHandler = self._start
        self._parser.EndElementHandler = self._end
        self._parser.CharacterDataHandler = self._chars
        self._parser.DefaultHandlerExpand = self._mark  # comments, declarations and the rest
        self._fed = 0
        self._marked = 0  # where the last parsed token started
        self._depth = 0
        self._loc: str | None = None  # the text of the open <loc>
        self.kind = ""
        self.locs: list[str] = []

    def feed(self, data: bytes, *, final: bool = False) -> None:
        self._parser.Parse(data, final)
        self._fed += len(data)
        # A huge start tag costs ~20 bytes per byte once parsed (expat's attribute tables and the
        # attrs dict), so it is refused while it is still being buffered.
        if self._fed - self._marked > MAX_XML_TOKEN:
            raise expat.ExpatError("sitemap token too long")

    def _mark(self, *_: object) -> None:
        self._marked = self._parser.CurrentByteIndex

    def _start(self, name: str, attrs: dict[str, str]) -> None:
        self._mark()
        self._depth += 1
        if self._depth > MAX_XML_DEPTH:  # expat keeps every open element
            raise expat.ExpatError("sitemap nested too deeply")
        self.kind = self.kind or _local(name)
        if _local(name) == "loc":
            self._loc = ""

    def _end(self, name: str) -> None:
        self._mark()
        self._depth -= 1
        if self._loc is not None and _local(name) == "loc":
            if len(self._loc) <= MAX_URL_LENGTH:
                self.locs.append(self._loc.strip())
            self._loc = None

    def _chars(self, data: str) -> None:
        self._mark()
        if self._loc is not None and len(self._loc) <= MAX_URL_LENGTH:  # longer is dropped
            self._loc += data


def _refuse_dtd(*_: object) -> None:
    raise expat.ExpatError("sitemap has a DTD")


def _local(name: str) -> str:
    return name.rsplit(":", 1)[-1]  # without the namespace prefix


async def fetch_robots(
    client: SafeHttpClient, origin: str, *, user_agent: str, required: bool = False
) -> Robots:
    """robots.txt for an origin (RFC 9309): 2xx is parsed, 4xx allows everything, any other
    status disallows everything, and so does a fetch error unless `required` (then it raises)."""
    try:
        response = await client.get(
            f"{origin}/robots.txt", headers={"User-Agent": user_agent}, max_bytes=ROBOTS_MAX_BYTES
        )
    except FetchError:
        if required:
            raise
        text = DISALLOW_ALL
    else:
        if 200 <= response.status < 300:
            text = response.content.decode("utf-8-sig", "replace")  # a BOM would hide line 1
        else:
            text = "" if 400 <= response.status < 500 else DISALLOW_ALL
    return Robots(text, ROBOTS_AGENT)


async def crawl(
    client: SafeHttpClient,
    start_url: str,
    *,
    user_agent: str,
    max_pages: int = MAX_PAGES,
    max_seconds: float = MAX_SECONDS,
    on_page: Callable[[int], Awaitable[None]] | None = None,
) -> CrawlResult:
    """Raises the home page's FetchError, robots_disallowed or homepage_unavailable; any other
    page that fails is skipped and counted in `skipped`."""
    deadline = time.monotonic() + max_seconds
    headers = {"User-Agent": user_agent}
    start_host = urlsplit(start_url).hostname or ""
    start_origin = origin_of(start_url)
    result = CrawlResult(pages=[], fetched=0)
    robots = result.robots

    def check_time() -> None:
        if time.monotonic() >= deadline:
            raise _OutOfTime

    async def get(url: str) -> FetchResponse:
        check_time()
        return await client.get(url, headers=headers)

    async def rules(origin: str) -> Robots:
        """robots.txt for an origin, fetched the first time it is seen (RFC 9309)."""
        if origin not in robots:
            check_time()
            # A fetch error on the start origin is raised: the site is unreachable.
            robots[origin] = await fetch_robots(
                client, origin, user_agent=user_agent, required=origin == start_origin
            )
        return robots[origin]

    async def allowed(url: str) -> bool:
        return (await rules(origin_of(url))).allowed(url)

    def origin_over_cap(url: str) -> bool:
        """A new origin past MAX_ORIGINS: wildcard DNS must not mean one robots fetch per host."""
        return origin_of(url) not in robots and len(robots) >= MAX_ORIGINS

    async def sitemap_entries(site: str, budget: int) -> list[str | None]:
        """At most `budget` <loc> URLs from the start host's sitemaps, one <sitemapindex> level
        deep. Each document is streamed, with deadline checks between chunks, and read for at
        most MAX_HREFS_PER_PAGE entries."""
        listed = (await rules(start_origin)).sitemaps or [f"{start_origin}/sitemap.xml"]
        todo = deque((url, True) for url in listed)
        found: list[str | None] = []
        documents = 0
        while todo and documents < MAX_SITEMAPS and len(found) < budget:
            url, top = todo.popleft()
            if _same_site(url, "", site) is None:
                continue
            documents += 1
            reader = _Locs()
            try:
                response = await get(url)
                if not 200 <= response.status < 300:
                    continue
                for start in range(0, len(response.content), LINK_CHUNK):
                    reader.feed(response.content[start : start + LINK_CHUNK])
                    if len(reader.locs) >= MAX_HREFS_PER_PAGE:
                        break
                    check_time()
                    await asyncio.sleep(0)  # parsing is CPU-only: let the job heartbeat run
                else:
                    reader.feed(b"", final=True)  # expat may still hold back the last bytes
            except (FetchError, expat.ExpatError, LookupError, ValueError):
                continue  # a broken sitemap is skipped, the crawl goes on
            locs = reader.locs[:MAX_HREFS_PER_PAGE]
            if reader.kind == "sitemapindex" and top:
                todo.extend((loc, False) for loc in locs)
            elif reader.kind == "urlset":
                found.extend(_same_site(url, loc, site) for loc in locs[: budget - len(found)])
        return found

    try:
        if not await allowed(start_url):
            raise robots_disallowed(start_host)
        home = await get(start_url)
        result.fetched = 1
        if not await allowed(home.url):
            raise robots_disallowed(start_host)
        if not _is_html(home):
            raise homepage_unavailable(start_host)
        site = site_of(urlsplit(home.url).hostname or start_host)
        stored: set[str] = set()
        seen = {urldefrag(start_url).url}
        frontier: deque[str] = deque()
        max_queued = QUEUE_FACTOR * max_pages

        async def store(page: FetchResponse) -> None:
            content_type = page.headers.get("content-type", "")[:255]
            result.pages.append(CrawledPage(page.url, page.status, content_type, page.content))
            stored.add(urldefrag(page.url).url)
            parser, read = _Hrefs(), 0
            text = decode_html(page.headers.get("content-type", ""), page.content)
            for start in range(0, len(text), LINK_CHUNK):
                parser.feed(text[start : start + LINK_CHUNK])
                hrefs, parser.found = parser.found[: MAX_HREFS_PER_PAGE - read], []
                read += len(hrefs)
                enqueue(_same_site(page.url, href, site) for href in hrefs)
                if read >= MAX_HREFS_PER_PAGE or len(seen) >= max_queued:
                    return  # the rest of the page can add nothing
                if len(parser.rawdata) >= LINK_CHUNK or parser.events >= MAX_HTML_EVENTS:
                    # A whole chunk left unparsed is one unfinished tag that HTMLParser would
                    # rescan on every feed; too many events means hostile, not real, markup.
                    return
                check_time()
                await asyncio.sleep(0)  # parsing is CPU-only: let the job heartbeat run

        def enqueue(urls: Iterable[str | None]) -> None:
            for url in urls:
                if len(seen) >= max_queued:
                    return
                if url is not None and url not in seen:
                    seen.add(url)
                    frontier.append(url)

        seen.add(urldefrag(home.url).url)
        await store(home)
        enqueue(await sitemap_entries(site, max_queued - len(seen)))

        while frontier:
            if result.fetched >= max_pages:
                result.stopped = "page_limit"
                break
            check_time()  # robots-blocked URLs never reach get()
            url = frontier.popleft()
            if origin_over_cap(url):
                result.skipped["origin_limit"] += 1
                continue
            if not await allowed(url):
                result.skipped["robots"] += 1
                await asyncio.sleep(0)  # rule checks are CPU-only: let the job heartbeat run
                continue
            if on_page is not None:
                await on_page(result.fetched)
            response: FetchResponse | None = None
            try:
                response = await get(url)
            except FetchError as exc:
                result.skipped["too_large" if exc.code == "too_large" else "fetch_error"] += 1
            result.fetched += 1
            if response is None:
                continue
            final = urldefrag(response.url).url
            if _same_site(final, "", site) is None:
                result.skipped["off_site"] += 1
            elif origin_over_cap(final):
                result.skipped["origin_limit"] += 1
            elif not await allowed(final):
                result.skipped["robots"] += 1
            elif final in stored:
                result.skipped["duplicate"] += 1
            elif not _is_html(response):
                result.skipped["http_status" if response.status != 200 else "not_html"] += 1
            else:
                seen.add(final)
                await store(response)
    except _OutOfTime:
        result.stopped = "time_limit"
    return result


async def store_pages(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    job_id: uuid.UUID,
    pages: list[CrawledPage],
    extractions: list[PageExtraction],
) -> None:
    """Replaces the job's stored pages, each with its extraction, in one transaction, so a rerun
    leaves one set (NFR-R1)."""
    await db.execute(delete(CrawlPage).where(CrawlPage.job_id == job_id))
    db.add_all(
        CrawlPage(
            workspace_id=workspace_id,
            brand_id=brand_id,
            job_id=job_id,
            position=i,
            url=page.url,
            status_code=page.status_code,
            content_type=page.content_type,
            content=page.content,
            extraction=extraction.model_dump(mode="json"),
        )
        for i, (page, extraction) in enumerate(zip(pages, extractions, strict=True))
    )
    await db.commit()


async def purge_expired_pages(db: AsyncSession) -> int:
    """Deletes raw pages older than RAW_PAGE_RETENTION in every workspace (no commit)."""
    result = await db.execute(
        delete(CrawlPage).where(CrawlPage.created_at < func.now() - RAW_PAGE_RETENTION)
    )
    return cast(CursorResult[Any], result).rowcount
