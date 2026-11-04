"""Page extraction (FR-B3): what a crawled page says about the brand, read by one streaming
HTML reader, plus the brand colours of the home page's logo and hero image.

Page HTML is attacker-supplied, so it is never parsed into a tree: the reader keeps only capped
values, stops at an event cap or an unfinished token, and checks the deadline between chunks.
"""

import asyncio
import io
import json
import math
import re
import struct
import time
from collections import Counter
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urlsplit

from PIL import Image

from app.core.safe_http import FetchError, SafeHttpClient
from app.domain.brands import (
    Colour,
    Heading,
    LogoCandidate,
    LogoSource,
    PageExtraction,
    PageImage,
    SocialLink,
)
from app.services.brand_intake.crawl import (
    LINK_CHUNK,
    MAX_HTML_EVENTS,
    absolute_url,
    decode_html,
    fetch_robots,
    media_type,
    origin_of,
    site_of,
)
from app.services.brand_intake.robots import Robots

MAX_LINE = 300  # characters of a title, heading, alt text, address or opening hours
MAX_DESCRIPTION = 2000
MAX_META_KEYS = 50  # per og and twitter
MAX_META_KEY = 100
MAX_META_VALUE = 2000
MAX_LD_BLOCKS = 10
MAX_LD_NODES = 20
MAX_LD_CHARS = 64 * 1024  # a longer JSON-LD block is dropped unparsed
MAX_LD_DEPTH = 10  # deeper JSON-LD values are dropped
MAX_HEADINGS = 50
MAX_TEXT = 20_000
MAX_IMAGES = 50
MAX_DIMENSION = 100_000
MAX_LOGOS = 20
MAX_SOCIAL = 20
MAX_PHONES = 10
MAX_PHONE = 32
MIN_PHONE_DIGITS = 6
MAX_EMAILS = 10
MAX_EMAIL = 254
MAX_ADDRESSES = 10
MAX_HOURS = 20
MAX_LANGUAGE = 35

LOGO_FETCHES = 2
HERO_FETCHES = 1
MAX_ROBOTS_FETCHES = 3  # robots.txt of origins the crawl did not read, per colour step
# No ICO: Pillow decodes an ICO's embedded frame inside Image.open, before the pixel cap holds.
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
IMAGE_FORMATS = ["PNG", "JPEG", "GIF", "WEBP"]
MAX_IMAGE_PIXELS = 16_000_000
PALETTE_SIZE = 64  # images are reduced to at most this many pixels a side
PALETTE_COLOURS = 5
MIN_ALPHA = 128
# What Pillow raises on a hostile or cut-off file; any of them only skips the image.
IMAGE_ERRORS = (
    OSError, ValueError, SyntaxError, EOFError, struct.error, Image.DecompressionBombError
)  # fmt: skip

SKIPPED = frozenset(
    {"script", "style", "noscript", "template", "svg", "iframe", "nav", "header", "footer",
     "aside", "form", "button", "select", "head"}
)  # fmt: skip
MAIN = frozenset({"main", "article"})
BLOCKS = frozenset({"p", "div", "li", "section", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6"})
HEADINGS = {f"h{n}": n for n in range(1, 7)}
LOGO_SOURCES: tuple[LogoSource, ...] = ("json_ld", "img", "apple_touch_icon", "icon", "og_image")
SOCIAL = {
    "facebook.com": "facebook", "instagram.com": "instagram", "x.com": "x", "twitter.com": "x",
    "linkedin.com": "linkedin", "tiktok.com": "tiktok", "youtube.com": "youtube",
    "pinterest.com": "pinterest", "threads.net": "threads",
}  # fmt: skip
SHARE_PATHS = ("/share", "/intent")  # "/share" also covers /sharer and /sharing
PHONE_CHARS = frozenset("+0123456789 ()-.")
POSTAL_PARTS = ("streetAddress", "addressLocality", "addressRegion", "postalCode")

_SURROGATE = re.compile("[\ud800-\udfff]")
_DROP = object()


def _clean(text: str) -> str:
    """Storable text: Postgres JSONB rejects NUL and asyncpg cannot encode a lone surrogate."""
    return _SURROGATE.sub("\ufffd", text.replace("\x00", ""))


def _storable(value: Any, depth: int) -> Any:
    """A JSON value with its strings cleaned, or _DROP when it is a non-finite float or a
    container nested deeper than MAX_LD_DEPTH."""
    if isinstance(value, str):
        return _clean(value)
    if isinstance(value, float) and not math.isfinite(value):
        return _DROP
    if isinstance(value, dict | list) and depth > MAX_LD_DEPTH:
        return _DROP
    if isinstance(value, dict):
        out = ((_clean(k), _storable(v, depth + 1)) for k, v in value.items())
        return {k: v for k, v in out if v is not _DROP}
    if isinstance(value, list):
        return [v for v in (_storable(v, depth + 1) for v in value) if v is not _DROP]
    return value


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _line(text: str) -> str:
    return " ".join(text.split())[:MAX_LINE]


def _add(items: list[str], value: str, cap: int) -> None:
    if value and len(items) < cap and value not in items:
        items.append(value)


def _dimension(value: str | None) -> int | None:
    if value is None or len(value) > 6 or not (value.isascii() and value.isdigit()):
        return None
    return int(value) if int(value) <= MAX_DIMENSION else None


class _Text:
    """Whitespace-collapsed text that stops growing at `cap` characters. Block boundaries put
    `line` between the text before and after them."""

    def __init__(self, cap: int, line: str = "\n") -> None:
        self._parts: list[str] = []
        self._size = 0
        self._sep = ""
        self._cap = cap
        self._line = line

    def add(self, data: str) -> None:
        if self._size >= self._cap:
            return
        if data[:1].isspace():
            self._space()
        if words := " ".join(data.split()):
            piece = (self._sep + words)[: self._cap - self._size]
            self._parts.append(piece)
            self._size += len(piece)
            self._sep = ""
        if data[-1:].isspace():
            self._space()

    def _space(self) -> None:
        if self._size and not self._sep:
            self._sep = " "

    def newline(self) -> None:
        if self._size:
            self._sep = self._line

    def value(self) -> str:
        return "".join(self._parts).strip()


class _Page(HTMLParser):
    """Reads one page's FR-B3 fields as its HTML is fed in. Only capped values are kept and no
    tree is built, so a hostile page's memory and time stay bounded."""

    def __init__(self, url: str) -> None:
        super().__init__()
        self.url = url
        self.events = 0  # parser callbacks, capped at MAX_HTML_EVENTS like the link reader
        self._open: Counter[str] = Counter()  # open SKIPPED and MAIN elements
        self._skipped = 0  # how many of them are SKIPPED
        self.language: str | None = None
        self._html_seen = False
        self.title: str | None = None
        self._title_seen = False
        self._title: _Text | None = None
        self.description: str | None = None
        self.og: dict[str, str] = {}
        self.twitter: dict[str, str] = {}
        self.json_ld: list[dict[str, Any]] = []
        self._ld_open = False
        self._ld: list[str] | None = None  # the open block's text; None once it is dropped
        self._ld_size = 0
        self._ld_blocks = 0
        self.headings: list[Heading] = []
        self._heading: _Text | None = None
        self._heading_level = 0
        self._address: _Text | None = None
        self.main_text = _Text(MAX_TEXT)
        self.body_text = _Text(MAX_TEXT)
        self.images: dict[str, PageImage] = {}
        self.logos: dict[LogoSource, list[str]] = {source: [] for source in LOGO_SOURCES}
        self.social: dict[str, str] = {}
        self.phones: list[str] = []
        self.emails: list[str] = []
        self.addresses: list[str] = []
        self.hours: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.events += 1
        a = dict(attrs)
        if tag in SKIPPED or tag in MAIN:
            self._open[tag] += 1
            self._skipped += tag in SKIPPED
        if tag in BLOCKS:
            self._newline()
        if tag in HEADINGS:
            self._end_heading()
            if len(self.headings) < MAX_HEADINGS:
                self._heading, self._heading_level = _Text(MAX_LINE, " "), HEADINGS[tag]
        elif tag == "title":
            if not self._title_seen and not self._open["svg"]:
                self._title_seen, self._title = True, _Text(MAX_LINE, " ")
        elif tag == "address":
            self._end_address()
            self._address = _Text(MAX_LINE, " ")
        elif tag == "html":
            if not self._html_seen and (lang := a.get("lang")) is not None:
                self._html_seen = True
                lang = lang.strip()
                self.language = lang if lang and len(lang) <= MAX_LANGUAGE else None
        elif tag == "meta":
            self._meta(a)
        elif tag == "script":
            if media_type(a.get("type") or "") == "application/ld+json":
                self._ld_blocks += 1
                self._ld_open, self._ld_size = True, 0
                self._ld = [] if self._ld_blocks <= MAX_LD_BLOCKS else None
        elif tag == "img":
            self._img(a)
        elif tag == "link":
            rel = (a.get("rel") or "").lower().split()
            href = a.get("href")
            if href is not None and "apple-touch-icon" in rel:
                self._logo("apple_touch_icon", href)
            elif href is not None and "icon" in rel:
                self._logo("icon", href)
        elif tag == "a":
            self._a(a.get("href") or "")

    def handle_endtag(self, tag: str) -> None:
        self.events += 1
        if self._open[tag]:
            self._open[tag] -= 1
            self._skipped -= tag in SKIPPED
        if tag in BLOCKS:
            self._newline()
        if tag in HEADINGS:
            self._end_heading()
        elif tag == "title" and self._title is not None:
            self.title, self._title = self._title.value() or None, None
        elif tag == "address":
            self._end_address()
        elif tag == "script" and self._ld_open:
            self._end_ld()

    def handle_data(self, data: str) -> None:
        self.events += 1
        if self._ld_open:  # a JSON-LD script: its text is nothing else
            if self._ld is not None:
                self._ld_size += len(data)
                if self._ld_size > MAX_LD_CHARS:
                    self._ld = None
                else:
                    self._ld.append(data)
            return
        for text in (self._title, self._heading, self._address):
            if text is not None:
                text.add(data)
        if not self._skipped:
            in_main = self._open["main"] or self._open["article"]
            (self.main_text if in_main else self.body_text).add(data)

    def handle_comment(self, data: str) -> None:
        self.events += 1

    def handle_decl(self, decl: str) -> None:
        self.events += 1

    def handle_pi(self, data: str) -> None:
        self.events += 1

    def unknown_decl(self, data: str) -> None:
        self.events += 1

    def _newline(self) -> None:
        for text in (self.main_text, self.body_text, self._heading, self._address):
            if text is not None:
                text.newline()

    def _end_heading(self) -> None:
        if self._heading is not None and (text := self._heading.value()):
            self.headings.append(Heading(level=self._heading_level, text=text))
        self._heading = None

    def _end_address(self) -> None:
        if self._address is not None:
            _add(self.addresses, self._address.value(), MAX_ADDRESSES)
        self._address = None

    def _meta(self, a: dict[str, str | None]) -> None:
        content = a.get("content")
        if content is None:
            return
        name = (a.get("name") or "").lower()
        if name == "description" and self.description is None:
            self.description = content.strip()[:MAX_DESCRIPTION] or None
        for key in ((a.get("property") or "").lower(), name):
            if key.startswith("og:"):
                target = self.og
            elif key.startswith("twitter:"):
                target = self.twitter
            else:
                continue
            if (
                key not in target
                and len(target) < MAX_META_KEYS
                and len(key) <= MAX_META_KEY
                and len(content) <= MAX_META_VALUE
            ):
                target[key] = content

    def _img(self, a: dict[str, str | None]) -> None:
        src = a.get("src")
        if src is None:
            return
        if any("logo" in (a.get(k) or "").lower() for k in ("alt", "class", "id", "src")):
            self._logo("img", src)
        if len(self.images) >= MAX_IMAGES or (url := absolute_url(self.url, src)) is None:
            return
        if url not in self.images:
            alt = a.get("alt")
            self.images[url] = PageImage(
                url=url,
                alt=None if alt is None else alt[:MAX_LINE],
                width=_dimension(a.get("width")),
                height=_dimension(a.get("height")),
            )

    def _logo(self, source: LogoSource, href: str) -> None:
        urls = self.logos[source]
        if len(urls) < MAX_LOGOS and (url := absolute_url(self.url, href)) is not None:
            urls.append(url)

    def _a(self, href: str) -> None:
        href = href.strip()
        scheme = href[:7].lower()
        if scheme.startswith("tel:"):
            if len(self.phones) < MAX_PHONES:
                self._phone(unquote(href[4:]))
        elif scheme == "mailto:":
            if len(self.emails) < MAX_EMAILS:
                self._email(unquote(href[7:].split("?", 1)[0]))
        else:
            self._social(href)

    def _phone(self, raw: str) -> None:
        phone = "".join(c for c in raw if c in PHONE_CHARS).strip()
        if sum(c.isdigit() for c in phone) >= MIN_PHONE_DIGITS and len(phone) <= MAX_PHONE:
            _add(self.phones, phone, MAX_PHONES)

    def _email(self, raw: str) -> None:
        email = _clean(raw).strip()
        if email.count("@") == 1 and len(email) <= MAX_EMAIL:
            _add(self.emails, email, MAX_EMAILS)

    def _social(self, href: str) -> None:
        if len(self.social) >= MAX_SOCIAL or (url := absolute_url(self.url, href)) is None:
            return
        parts = urlsplit(url)
        platform = SOCIAL.get(site_of(parts.hostname or ""))
        path = parts.path.lower()
        if platform is not None and path not in ("", "/") and not path.startswith(SHARE_PATHS):
            self.social.setdefault(url, platform)

    def _end_ld(self) -> None:
        self._ld_open = False
        parts, self._ld = self._ld, None
        if parts is None:
            return
        try:
            data = json.loads("".join(parts))
        except (ValueError, RecursionError):
            return
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            data = data["@graph"]
        for item in data if isinstance(data, list) else [data]:
            if len(self.json_ld) >= MAX_LD_NODES:
                return
            if isinstance(item, dict):
                node: dict[str, Any] = _storable(item, 1)
                self.json_ld.append(node)
                self._node(node)

    def _node(self, node: dict[str, Any]) -> None:
        """Logo, social links, contact and hours from a JSON-LD node's top-level keys."""
        logo = node.get("logo")
        if isinstance(logo, dict):
            logo = logo.get("url")
        if isinstance(logo, str):
            self._logo("json_ld", logo)
        for url in _strings(node.get("sameAs")):
            self._social(url)
        for phone in _strings(node.get("telephone")):
            self._phone(phone)
        for email in _strings(node.get("email")):
            self._email(email)
        address = node.get("address")
        if isinstance(address, dict):  # a PostalAddress
            country = address.get("addressCountry")
            if isinstance(country, dict):
                country = country.get("name")
            parts = [address.get(k) for k in POSTAL_PARTS] + [country]
            address = ", ".join(p.strip() for p in parts if isinstance(p, str) and p.strip())
        if isinstance(address, str):
            _add(self.addresses, _line(address), MAX_ADDRESSES)
        for hours in _strings(node.get("openingHours")):
            _add(self.hours, hours.strip()[:MAX_LINE], MAX_HOURS)
        specs = node.get("openingHoursSpecification")
        for spec in specs if isinstance(specs, list) else [specs]:
            if not isinstance(spec, dict):
                continue
            days = ",".join(d.rsplit("/", 1)[-1] for d in _strings(spec.get("dayOfWeek")))
            opens, closes = spec.get("opens"), spec.get("closes")
            if days and isinstance(opens, str) and isinstance(closes, str):
                _add(self.hours, f"{days} {opens}-{closes}"[:MAX_LINE], MAX_HOURS)

    def result(self, *, truncated: bool) -> PageExtraction:
        self._end_heading()
        self._end_address()
        if (og_image := self.og.get("og:image")) is not None:
            self._logo("og_image", og_image)
        logos: dict[str, LogoSource] = {}
        for source, urls in self.logos.items():  # best source first
            for url in urls:
                if len(logos) < MAX_LOGOS:
                    logos.setdefault(url, source)
        return PageExtraction(
            url=self.url,
            title=self.title,
            description=self.description,
            og=self.og,
            twitter=self.twitter,
            json_ld=self.json_ld,
            headings=self.headings,
            text=self.main_text.value() or self.body_text.value(),
            images=list(self.images.values()),
            logo_candidates=[LogoCandidate(url=u, source=s) for u, s in logos.items()],
            social_links=[SocialLink(platform=p, url=u) for u, p in self.social.items()],
            phones=self.phones,
            emails=self.emails,
            addresses=self.addresses,
            opening_hours=self.hours,
            language=self.language,
            truncated=truncated,
        )


async def extract_page(
    url: str, content_type: str, content: bytes, *, deadline: float
) -> PageExtraction:
    """The page's extraction, read in LINK_CHUNK chunks until the end, MAX_HTML_EVENTS, an
    unfinished token of LINK_CHUNK characters, a parser error or `deadline` (monotonic), each
    of which but the end sets `truncated`. Pure: no I/O."""
    page = _Page(url)
    text = _clean(decode_html(content_type, content))
    truncated = False
    try:
        for start in range(0, len(text), LINK_CHUNK):
            if time.monotonic() >= deadline:
                truncated = True
                break
            page.feed(text[start : start + LINK_CHUNK])
            if len(page.rawdata) >= LINK_CHUNK or page.events >= MAX_HTML_EVENTS:
                # A whole chunk left unparsed is one unfinished tag that HTMLParser would
                # rescan on every feed; too many events means hostile, not real, markup.
                truncated = True
                break
            await asyncio.sleep(0)  # parsing is CPU-only: let the job heartbeat run
        else:
            page.close()
    except AssertionError:  # what html.parser raises on markup it cannot handle
        truncated = True
    return page.result(truncated=truncated)


def _palette(data: bytes) -> list[str]:
    """Up to PALETTE_COLOURS hex colours of the image's opaque pixels, most frequent first."""
    with Image.open(io.BytesIO(data), formats=IMAGE_FORMATS) as img:
        if img.width * img.height > MAX_IMAGE_PIXELS:  # from the header, before any pixel
            raise ValueError("image has too many pixels")
        img.thumbnail((PALETTE_SIZE, PALETTE_SIZE))
        raw = img.convert("RGBA").tobytes()
    opaque = b"".join(raw[i : i + 3] for i in range(0, len(raw), 4) if raw[i + 3] >= MIN_ALPHA)
    if not opaque:
        return []
    quantised = Image.frombytes("RGB", (len(opaque) // 3, 1), opaque).quantize(PALETTE_COLOURS)
    palette = quantised.getpalette() or []
    counts = sorted(quantised.getcolors() or [], key=lambda c: -c[0])
    indexes = [i for _, i in counts if isinstance(i, int)]  # a "P" image counts palette indexes
    return ["#{:02x}{:02x}{:02x}".format(*palette[3 * i : 3 * i + 3]) for i in indexes]


async def brand_colours(
    client: SafeHttpClient,
    home: PageExtraction,
    *,
    user_agent: str,
    robots: dict[str, Robots],
    deadline: float,
) -> list[Colour]:
    """The home page's logo colours, then its hero image's, deduplicated by hex (FR-B3). The
    logo is the first non-og:image logo candidate that decodes, within LOGO_FETCHES fetches;
    the hero is og:image, else the first image that is not a logo candidate. Every image waits
    for its origin's robots.txt (NFR-C2; `robots` caches it per origin) and none is fetched
    after `deadline`. A failure only skips that image; the bytes are discarded."""
    headers = {"User-Agent": user_agent}
    robots_fetches = 0

    async def allowed(url: str) -> bool:
        nonlocal robots_fetches
        origin = origin_of(url)
        if origin not in robots:
            if robots_fetches >= MAX_ROBOTS_FETCHES or time.monotonic() >= deadline:
                return False
            robots_fetches += 1
            robots[origin] = await fetch_robots(client, origin, user_agent=user_agent)
        return robots[origin].allowed(url)

    async def first_palette(urls: list[str], fetches: int) -> tuple[str, list[str]] | None:
        for url in urls:
            if fetches == 0:
                break
            if not await allowed(url):
                continue
            if time.monotonic() >= deadline:
                break
            fetches -= 1
            try:
                response = await client.get(url, headers=headers)
            except FetchError:
                continue
            media = media_type(response.headers.get("content-type", ""))
            if not 200 <= response.status < 300 or media not in IMAGE_TYPES:
                continue
            try:
                return url, await asyncio.to_thread(_palette, response.content)
            except IMAGE_ERRORS:
                continue
        return None

    logo_urls = [c.url for c in home.logo_candidates if c.source != "og_image"]
    og_image = home.og.get("og:image")
    hero = None if og_image is None else absolute_url(home.url or "", og_image)
    if hero is None:
        logos = {c.url for c in home.logo_candidates}
        hero = next((i.url for i in home.images if i.url not in logos), None)
    found: dict[str, Colour] = {}
    for source, urls, fetches in (
        ("logo", logo_urls, LOGO_FETCHES),
        ("hero", [] if hero is None else [hero], HERO_FETCHES),
    ):
        if (image := await first_palette(urls, fetches)) is not None:
            for hex_ in image[1]:
                found.setdefault(hex_, Colour(hex=hex_, source=source, url=image[0]))
    return list(found.values())
