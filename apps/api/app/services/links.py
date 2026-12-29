"""Short links (FR-I7): every http(s) URL in a published variant becomes `<origin>/l/<code>`,
redirecting to the URL with UTM parameters, and each human click is logged without any visitor
detail. The rewrite runs in publishing._spec, so stored variants keep their original URLs."""

import hashlib
import hmac
import re
import secrets
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, get_args
from urllib.parse import quote, unquote, urlsplit

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.settings import get_settings
from app.domain.brands import Brand, BrandProfileVersion
from app.domain.links import LinkClick, ShortLink
from app.domain.posts import PostVariant
from app.domain.strategy import LINK_IN_TEXT, Platform
from app.services import post_generation, rate_limit
from app.services.compliance.gate import URL_TRAILING
from app.services.strategy import calendar

log = structlog.get_logger()

CODE = re.compile(r"[A-Za-z0-9_-]{11}")
# A URL in free text: parentheses and apostrophes may follow the host (Foo_(bar), it's-here);
# _url then cuts where the surrounding text resumes.
URL = re.compile(r"https?://[^\s<>\"'()\]/?#]*(?:[/?#][^\s<>\"\]]*)?", re.IGNORECASE)
# The stdlib codec is IDNA 2003: it maps these to other letters, so another registered domain.
IDNA_DEVIATIONS = "\u00df\u03c2\u200c\u200d"  # ß, final sigma, ZWNJ, ZWJ
SHORT_PATH = re.compile(r"/l/[A-Za-z0-9_-]{11}")  # an existing short link, on any host
SHORT_EXTRA = len("/l/") + 11  # what a short URL adds to its origin
UTM = ("utm_source", "utm_medium", "utm_campaign", "utm_content")
PLATFORMS: tuple[Platform, ...] = get_args(Platform)

# Casefolded substrings of a User-Agent that mark a bot, previewer or script: no click is logged.
BOT_UA_TOKENS = (
    "bot",
    "crawl",
    "spider",
    "slurp",
    "facebookexternalhit",
    "facebookcatalog",
    "embedly",
    "preview",
    "whatsapp",
    "curl",
    "wget",
    "python",
    "httpx",
    "aiohttp",
    "go-http-client",
    "java/",
    "okhttp",
    "libwww",
    "scrapy",
    "headlesschrome",
    "lighthouse",
    "node-fetch",
    "axios",
)
# The first class with a token in the casefolded User-Agent; else "other".
UA_CLASSES = (
    ("in_app", ("instagram", "fban", "fbav", "fb_iab", "linkedinapp")),
    ("mobile", ("mobi", "android", "iphone", "ipad")),
    ("desktop", ("windows", "macintosh", "x11", "cros")),
)
REFERRER_HOST = re.compile(r"[a-z0-9.-]{1,253}")
MISS_LIMIT, IP_LIMIT, BURST_LIMIT = 100, 60, 10  # per 10 minutes, 10 minutes, 1 minute
# shortcut: counters are per API process and reset on restart; upgrade to a shared key if counts
# across instances matter. Keys are HMACs under it, so no raw or stable IP hash is ever stored.
_PROCESS_KEY = secrets.token_bytes(32)


def origin() -> str:
    settings = get_settings()
    return settings.app_link_domain or settings.public_api_url


def rewritable(url: str) -> bool:
    """Whether a URL gets a short link: http(s), a valid host and port, no userinfo, and not
    already a short link."""
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises ValueError when out of range
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            return False
        if "@" in parts.netloc or any(c in parts.hostname for c in IDNA_DEVIATIONS):
            return False
        parts.hostname.encode("idna")
    except ValueError:  # UnicodeError (an empty or too long IDNA label) is a ValueError too
        return False
    return SHORT_PATH.fullmatch(parts.path) is None


def _url(found: str) -> str:
    """The URL at the start of a URL match: cut at the first non-ASCII punctuation, symbol,
    separator or control character (。 — ” … emoji), then without trailing sentence punctuation,
    keeping a ")" that closes a "(" in the URL."""
    cut = (i for i, c in enumerate(found) if c > "\x7f" and unicodedata.category(c)[0] in "PSZC")
    url = found[: next(cut, len(found))]
    end, opened, closed = len(url), url.count("("), url.count(")")
    while end and url[end - 1] in URL_TRAILING:
        if url[end - 1] == ")":
            if opened >= closed:
                break
            closed -= 1
        end -= 1
    return url[:end]


def _matches(text: str) -> list[str]:
    """Each URL in free text."""
    return [_url(m) for m in URL.findall(text)]


def published_length(
    platform: Platform, text: str, hashtags: list[str], link: str | None = None
) -> int:
    """The caption's length once every rewritable URL in `text` is a short URL on the current
    origin, with the `link` where it is sent in the text."""
    if link and platform in LINK_IN_TEXT:
        sent = as_sent("", None, link)[2]
        return published_length(platform, text, hashtags) + len(f"\n\n{sent}")
    urls = [u for u in _matches(text) if rewritable(u)]
    caption = post_generation.compose(platform, text, hashtags)
    return len(caption) - sum(map(len, urls)) + len(urls) * (len(origin()) + SHORT_EXTRA)


def slug(name: str | None) -> str:
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].strip("-") or "brand"


def _ascii(url: str) -> str:
    """Non-ASCII, control characters and spaces as UTF-8 %XX; everything else as it is."""
    return "".join(c if "!" <= c <= "~" else quote(c, safe="") for c in url)


def target(url: str, utm: str) -> str:
    """The redirect target of a rewritable URL: scheme and host normalised, UTM parameters
    replaced, the rest as written."""
    parts = urlsplit(url)
    netloc = parts.netloc.lower()  # an IPv6 literal is kept as written, lowercased
    if not netloc.startswith("["):
        assert parts.hostname is not None  # rewritable
        _, colon, port = parts.netloc.partition(":")
        netloc = parts.hostname.encode("idna").decode("ascii") + colon + port
    kept = [
        seg for seg in parts.query.split("&") if seg and unquote(seg.partition("=")[0]) not in UTM
    ]
    query = "&".join([*kept, utm])
    fragment = "#" + parts.fragment if "#" in url else ""
    return _ascii(f"{parts.scheme.lower()}://{netloc}{parts.path}?{query}{fragment}")


async def _utm(
    s: AsyncSession, v: PostVariant, brand_id: uuid.UUID, scheduled_for: datetime
) -> str:
    timezone = await s.scalar(select(Brand.timezone).where(Brand.id == brand_id))
    assert timezone is not None
    fields = await s.scalar(
        select(BrandProfileVersion.fields)
        .where(BrandProfileVersion.brand_id == brand_id, BrandProfileVersion.version.is_not(None))
        .order_by(BrandProfileVersion.version.desc())
        .limit(1)
    )
    name = fields["name"]["value"] if fields else None
    month = scheduled_for.astimezone(calendar.zone(timezone)).strftime("%Y%m")
    return (
        f"utm_source={v.platform}&utm_medium=social"
        f"&utm_campaign={slug(name)}-{month}&utm_content={v.post_id}"
    )


async def rewrite(
    s: AsyncSession,
    v: PostVariant,
    brand_id: uuid.UUID,
    scheduled_for: datetime,
    *,
    resend: bool,
) -> tuple[str, str | None, str | None]:
    """The variant's text, first comment and link as sent, every rewritable URL replaced by its
    stored short URL. Rows are added in `s` (no commit), so they commit with the attempt."""
    stored = await _stored(s, v.id)
    if resend and not stored:
        # First sent before short links existed: the content under that key stays the same.
        # shortcut: decided per variant, not per attempt, so an in-doubt attempt made by a
        # pre-short-links worker after a newer worker stored rows (old and new builds running at
        # once) is re-sent shortened; record per attempt whether it was rewritten if rolling
        # deploys ever mix builds.
        return v.text, v.first_comment, v.link
    texts = [v.text, v.first_comment or ""]
    urls = [u for t in texts for u in _matches(t)]
    for u in urls:
        if not rewritable(u):
            log.info("link_not_shortened", post_variant_id=str(v.id))
    urls = [u for u in urls if rewritable(u)]
    if v.link is not None and rewritable(v.link):
        urls.append(v.link)
    missing = [u for u in dict.fromkeys(urls) if _sha(u) not in stored]
    if missing:
        utm = await _utm(s, v, brand_id, scheduled_for)
        for u in missing:
            # A code collision fails the transaction, and the publish job retries.
            code = secrets.token_urlsafe(8)
            await s.execute(
                insert(ShortLink)
                .values(
                    workspace_id=v.workspace_id,
                    brand_id=brand_id,
                    post_id=v.post_id,
                    post_variant_id=v.id,
                    platform=v.platform,
                    code=code,
                    url_hash=_sha(u),
                    short_url=f"{origin()}/l/{code}",
                    target_url=target(u, utm),
                )
                .on_conflict_do_nothing(index_elements=["post_variant_id", "url_hash"])
            )
        stored = await _stored(s, v.id)

    return _shorten(v.text, v.first_comment, v.link, lambda u: stored[_sha(u)])


def as_sent(
    text: str, first_comment: str | None, link: str | None
) -> tuple[str, str | None, str | None]:
    """`rewrite`'s output without the database: every URL it would shorten becomes a stand-in
    short URL of the same length on the current origin (review checks the post as sent)."""
    stand_in = f"{origin()}/l/" + "x" * 11
    return _shorten(text, first_comment, link, lambda _: stand_in)


def _shorten(
    text: str, first_comment: str | None, link: str | None, short: Callable[[str], str]
) -> tuple[str, str | None, str | None]:
    """Text and first comment with each rewritable URL replaced by `short(url)`, keeping what
    the URL match had after the URL; the link replaced whole when rewritable."""

    def replace(m: re.Match[str]) -> str:
        u = _url(m.group())
        return short(u) + m.group()[len(u) :] if rewritable(u) else m.group()

    comment = URL.sub(replace, first_comment) if first_comment is not None else None
    whole = short(link) if link is not None and rewritable(link) else link
    return URL.sub(replace, text), comment, whole


async def _stored(s: AsyncSession, variant_id: uuid.UUID) -> dict[str, str]:
    """The variant's short URLs by the sha256 of their original URL."""
    rows = await s.execute(
        select(ShortLink.url_hash, ShortLink.short_url).where(
            ShortLink.post_variant_id == variant_id
        )
    )
    return dict(rows.all())


async def discard(s: AsyncSession, variant_id: uuid.UUID) -> None:
    """Drops the rows rewrite added in this transaction (no commit): a refused variant was never
    sent, so none of its links are tracked."""
    await s.execute(
        delete(ShortLink).where(
            ShortLink.post_variant_id == variant_id, ShortLink.created_at == func.now()
        )
    )


def _sha(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()


def _key(value: str) -> str:
    return hmac.new(_PROCESS_KEY, value.encode(), hashlib.sha256).hexdigest()[:32]


def is_bot(ua: str) -> bool:
    return not ua.strip() or any(t in ua.casefold() for t in BOT_UA_TOKENS)


def ua_class(ua: str) -> str:
    folded = ua.casefold()
    return next((c for c, tokens in UA_CLASSES if any(t in folded for t in tokens)), "other")


def referrer_host(referer: str | None) -> str | None:
    """The Referer's host only: its path and query can carry search terms or user ids."""
    if referer is None:
        return None
    try:
        parts = urlsplit(referer)
    except ValueError:
        return None
    host = parts.hostname
    if parts.scheme not in ("http", "https") or host is None:
        return None
    return host if REFERRER_HOST.fullmatch(host) else None


async def follow(db: AsyncSession, code: str, ip: str, ua: str | None, referer: str | None) -> str:
    """The stored target of `code`; logs the click unless it is a bot or over a limit. A miss is
    404 link_not_found, and 429 after MISS_LIMIT misses from one IP in 10 minutes."""
    link = None
    if CODE.fullmatch(code):  # a malformed code never reaches the lookup
        link = await db.scalar(select(ShortLink).where(ShortLink.code == code))
    if link is None:
        count, retry_after = await rate_limit.hit(db, "link_miss:" + _key(ip), 600)
        if count > MISS_LIMIT:
            raise rate_limit.too_many(retry_after)
        raise AppError("link_not_found", 404, "This link does not exist.")
    target_url = link.target_url
    if ua is None or is_bot(ua):
        return target_url
    click = LinkClick(
        workspace_id=link.workspace_id,
        short_link_id=link.id,
        brand_id=link.brand_id,
        post_id=link.post_id,
        post_variant_id=link.post_variant_id,
        platform=link.platform,
        ua_class=ua_class(ua),
        referrer_host=referrer_host(referer),
    )
    if (await rate_limit.hit(db, "link_ip:" + _key(ip), 600))[0] > IP_LIMIT:
        return target_url
    if (await rate_limit.hit(db, "link_burst:" + _key(ip + "\n" + ua), 60))[0] > BURST_LIMIT:
        return target_url
    db.add(click)
    await db.commit()
    return target_url


async def post_clicks(
    db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID
) -> list[dict[str, Any]]:
    """One entry per variant in platform order: its short links and logged clicks."""
    await post_generation.get(db, workspace_id, post_id)
    variants = await db.execute(
        select(PostVariant.id, PostVariant.platform).where(PostVariant.post_id == post_id)
    )
    links = await _counts(db, ShortLink.post_variant_id, ShortLink.post_id == post_id)
    clicks = await _counts(db, LinkClick.post_variant_id, LinkClick.post_id == post_id)
    return [
        {"platform": platform, "links": links.get(i, 0), "clicks": clicks.get(i, 0)}
        for i, platform in sorted(variants.all(), key=lambda r: PLATFORMS.index(r[1]))
    ]


async def _counts(db: AsyncSession, column: Any, *where: Any) -> dict[Any, int]:
    rows = await db.execute(select(column, func.count()).where(*where).group_by(column))
    return dict(rows.all())


@dataclass(frozen=True)
class Window:
    """Local midnight `from_` to local midnight `to` in the brand's zone, and both in UTC."""

    timezone: str
    from_: date
    to: date
    start: datetime
    end: datetime


async def window(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    from_: date | None,
    to: date | None,
) -> Window:
    """The brand's window, by default the last 28 days; 422 invalid_range past 92 days."""
    timezone = await db.scalar(
        select(Brand.timezone).where(Brand.id == brand_id, Brand.workspace_id == workspace_id)
    )
    if timezone is None:  # deleted after authorize
        raise AppError("brand_not_found", 404, "Brand not found")
    tz = calendar.zone(timezone)
    today = calendar.now().astimezone(tz).date()
    tomorrow = today + timedelta(days=1)
    start, end = from_ or today - timedelta(days=27), to or tomorrow
    # Comparisons and a difference only, so far dates cannot overflow.
    if not (calendar.EARLIEST <= start < end <= tomorrow and (end - start).days <= 92):
        raise AppError(
            "invalid_range",
            422,
            "to must be after from and at most 92 days after it, from 2000 to tomorrow.",
        )
    return Window(
        timezone,
        start,
        end,
        calendar.to_utc(start, "00:00", tz),
        calendar.to_utc(end, "00:00", tz),
    )


async def brand_clicks(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    from_: date | None,
    to: date | None,
    platform: Platform | None = None,
) -> dict[str, Any]:
    """Clicks in the window: per platform with clicks, and the top 10 posts."""
    w = await window(db, workspace_id, brand_id, from_, to)
    where = [
        LinkClick.workspace_id == workspace_id,
        LinkClick.brand_id == brand_id,
        LinkClick.created_at >= w.start,
        LinkClick.created_at < w.end,
    ]
    if platform is not None:
        where.append(LinkClick.platform == platform)
    per_platform = await _counts(db, LinkClick.platform, *where)
    count = func.count().label("clicks")
    top = await db.execute(
        select(LinkClick.post_id, count)
        .where(*where)
        .group_by(LinkClick.post_id)
        .order_by(count.desc(), LinkClick.post_id)
        .limit(10)
    )
    return {
        "brand_id": brand_id,
        "timezone": w.timezone,
        "from": w.from_,
        "to": w.to,
        "total": sum(per_platform.values()),
        "platforms": [
            {"platform": p, "clicks": per_platform[p]} for p in PLATFORMS if p in per_platform
        ],
        "posts": [{"post_id": p, "clicks": n} for p, n in top.all()],
    }
