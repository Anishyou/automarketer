"""AggregatorClient (FR-H8): the Ayrshare-compatible publishing partner over SafeHttpClient. The
contract is fixed by tests/fixtures/aggregator/. Errors are vendor-neutral and never carry
response text; nothing but an AppError leaves the client."""

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from app.core.errors import AppError
from app.core.safe_http import FetchError, FetchResponse, MockTransport, Resolver, SafeHttpClient
from app.domain.social_accounts import PROFILE_KEY_RE
from app.domain.strategy import LINK_IN_TEXT, Platform

if TYPE_CHECKING:
    from app.providers.aggregator.fake import FakeAggregator

TIMEOUT = 60.0
# An unpublish holds the post's publish lock over its call; ending well inside a publish job's
# retry window (10 s + 20 s) lets a run that found the lock held go out on a later try.
DELETE_TIMEOUT = 15.0
MAX_BYTES = 256 * 1024
WIRE: dict[Platform, str] = {
    "instagram": "instagram",
    "facebook": "facebook",
    "gbp": "gmb",
    "linkedin": "linkedin",
}
FROM_WIRE = {wire: platform for platform, wire in WIRE.items()}
# errors[0].code -> our permanent code; any other 4xx is platform_rejected.
ERROR_CODES = {156: "account_disconnected", 137: "media_rejected", 110: "text_rejected"}
# Errors raised before anything was sent; every other FetchError may have reached the partner.
NEVER_SENT = {"invalid_url", "blocked_scheme", "blocked_address", "dns_error"}
REMOTE_ID_RE = re.compile(r"[\x20-\x7e]{1,200}")
# No controls, spaces or lone surrogates (they fail the UTF-8 encode of the DB write).
URL_RE = re.compile(r"https?://[^\x00-\x20\x7f-\x9f\ud800-\udfff]{1,2040}")
MAX_URL = 2048
MAX_HANDLE = 200
RECENT_POSTS = 50
RECENT_MAX_BYTES = 4 * 1024 * 1024  # 50 captions and their media addresses
MAX_CAPTION = 5_000
HIDDEN = ("Cc", "Cf", "Cs")
# PostMetrics field -> its analytics wire names, LinkedIn's last (FR-I1); a dict: publishers.base
# would be a cycle.
METRIC_FIELDS = {
    "impressions": ("impressionsCount", "impressionCount"),
    "reach": ("reachCount", "uniqueImpressionsCount"),
    "likes": ("likeCount",),
    "comments": ("commentsCount", "commentCount"),
    "shares": ("sharesCount", "shareCount"),
    "saves": ("savedCount",),
    "clicks": ("clicksCount", "clickCount"),
}
MAX_METRIC = 2_147_483_647  # the int4 column
Method = Literal["GET", "POST", "DELETE"]


class AggregatorError(AppError):
    """The partner definitely did not accept the request."""

    def __init__(self, code: str, retryable: bool) -> None:
        super().__init__(code, 502, "The publishing partner refused the request.")
        self.retryable = retryable


class AggregatorInDoubt(AppError):
    """post() only: the partner may have accepted the post."""

    def __init__(self) -> None:
        super().__init__(
            "aggregator_in_doubt", 502, "The publishing partner did not confirm the post."
        )


@dataclass(frozen=True)
class AggregatorPost:
    remote_id: str
    url: str | None


@dataclass(frozen=True)
class RecentPost:
    """A post already on the account, whoever made it (FR-N3)."""

    remote_id: str
    caption: str
    url: str | None
    media_type: str | None
    posted_at: datetime | None
    likes: int | None
    comments: int | None


def post_text(platform: Platform, caption: str, link: str | None) -> str:
    """The text as it is sent, which on some platforms ends with the link: the request body and
    validation both use this."""
    return f"{caption}\n\n{link}" if link and platform in LINK_IN_TEXT else caption


def _json(response: FetchResponse) -> Any:
    try:
        return json.loads(response.content)
    except ValueError:  # JSONDecodeError and UnicodeDecodeError
        return None


def _url(value: Any) -> str | None:
    if isinstance(value, str) and len(value) <= MAX_URL and URL_RE.fullmatch(value):
        return value
    return None


def _handle(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    kept = "".join(c for c in value if unicodedata.category(c) not in HIDDEN)
    return kept[:MAX_HANDLE] or None


def _caption(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    # The joiners stay: emoji and some scripts need them. Other invisible characters go.
    kept = "".join(
        c for c in value if c in "\n\u200c\u200d" or unicodedata.category(c) not in HIDDEN
    )
    return kept[:MAX_CAPTION].strip()


def _when(value: Any) -> datetime | None:
    try:
        at = datetime.fromisoformat(value)
        at = at.astimezone(UTC) if at.tzinfo else at.replace(tzinfo=UTC)
    except (TypeError, ValueError, OverflowError):
        return None
    return at if at.year >= 2010 and at <= datetime.now(UTC) + timedelta(days=1) else None


def _recent(value: Any) -> RecentPost | None:
    """None for an entry without a usable id."""
    if not isinstance(value, dict):
        return None
    remote_id = value.get("id")
    if not isinstance(remote_id, str) or not REMOTE_ID_RE.fullmatch(remote_id):
        return None
    media_type = value.get("mediaType")
    return RecentPost(
        remote_id=remote_id,
        caption=_caption(value.get("post")),
        url=_url(value.get("postUrl")),
        media_type=_caption(media_type)[:40].lower() or None,
        posted_at=_when(value.get("created")),
        likes=_metric(value.get("likeCount")),
        comments=_metric(value.get("commentsCount")),
    )


def _unavailable() -> AggregatorError:
    return AggregatorError("aggregator_unavailable", True)


def _metric(value: Any) -> int | None:
    return value if type(value) is int and 0 <= value <= MAX_METRIC else None


class AggregatorClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        domain: str,
        private_key: str,
        resolver: Resolver | None = None,
        transport: MockTransport | None = None,  # tests and the fake; None is the network
    ) -> None:
        self._base_url = base_url
        self._api_key = api_key
        self._domain = domain
        self._private_key = private_key
        self._resolver = resolver
        self._transport = transport
        self.fake: FakeAggregator | None = None  # set by build_aggregator in fake mode

    def __repr__(self) -> str:
        return f"AggregatorClient({self._base_url!r})"

    async def _send(
        self,
        method: Method,
        path: str,
        profile_key: str | None,
        body: dict[str, Any] | None,
        cap: float = TIMEOUT,
        max_bytes: int = MAX_BYTES,
    ) -> FetchResponse:
        """`method` with `body` as JSON (GET sends none); never follows a redirect."""
        headers = {"Authorization": f"Bearer {self._api_key}"}
        if profile_key is not None:
            headers["Profile-Key"] = profile_key
        url = self._base_url + path
        async with SafeHttpClient(
            resolver=self._resolver, transport=self._transport, timeout=cap, max_bytes=max_bytes
        ) as http:
            if method == "GET":
                return await http.get(url, headers=headers, follow_redirects=False)
            if method == "DELETE":
                return await http.delete(url, json=body, headers=headers)
            return await http.post(url, json=body, headers=headers)

    async def _call(
        self, method: Method, path: str, profile_key: str | None, body: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Every call but post: any failure is unavailable, except auth and rate limits."""
        try:
            response = await self._send(method, path, profile_key, body)
        except FetchError:
            raise _unavailable() from None
        if response.status in (401, 403):
            raise AggregatorError("aggregator_auth", True)
        if response.status == 429:
            raise AggregatorError("rate_limited", True)
        data = _json(response)
        if not 200 <= response.status < 300 or not isinstance(data, dict):
            raise _unavailable()
        return data

    async def create_profile(self, title: str) -> str:
        data = await self._call("POST", "/api/profiles/profile", None, {"title": title})
        key = data.get("profileKey")
        if data.get("status") != "success" or not isinstance(key, str):
            raise _unavailable()
        if not PROFILE_KEY_RE.fullmatch(key):
            raise _unavailable()
        return key

    async def delete_profile(self, profile_key: str) -> None:
        """Deletes the brand's profile and with it its connections (FR-L5). One the partner refuses
        for good (4xx) is `profile_not_deleted`."""
        try:
            response = await self._send("DELETE", "/api/profiles", profile_key, {}, DELETE_TIMEOUT)
        except FetchError:
            raise _unavailable() from None
        status = response.status
        if status in (401, 403):
            raise AggregatorError("aggregator_auth", True)
        if status == 429:
            raise AggregatorError("rate_limited", True)
        if 400 <= status < 500 and status != 408:
            raise AggregatorError("profile_not_deleted", False)
        data = _json(response)
        if not 200 <= status < 300 or not isinstance(data, dict) or data.get("status") != "success":
            raise _unavailable()

    async def connect_url(self, profile_key: str, redirect: str) -> str:
        body = {
            "domain": self._domain,
            "privateKey": self._private_key,
            "profileKey": profile_key,
            "redirect": redirect,
        }
        data = await self._call("POST", "/api/profiles/generateJWT", None, body)
        url = _url(data.get("url"))
        if data.get("status") != "success" or url is None:
            raise _unavailable()
        return url

    async def linked_accounts(self, profile_key: str) -> dict[Platform, str | None]:
        data = await self._call("GET", "/api/user", profile_key, None)
        active, names = data.get("activeSocialAccounts"), data.get("displayNames")
        if not isinstance(active, list) or not isinstance(names, list):
            raise _unavailable()
        linked: dict[Platform, str | None] = {}
        for wire in active:
            platform = FROM_WIRE.get(wire) if isinstance(wire, str) else None
            if platform is None or platform in linked:
                continue
            entry = next(
                (n for n in names if isinstance(n, dict) and n.get("platform") == wire), None
            )
            linked[platform] = _handle(entry.get("username")) if entry is not None else None
        return linked

    async def post(
        self,
        profile_key: str,
        *,
        platform: Platform,
        text: str,
        media_urls: list[str],
        first_comment: str | None,
        link: str | None,
        idempotency_key: str,
    ) -> AggregatorPost:
        wire = WIRE[platform]
        body: dict[str, Any] = {
            "post": post_text(platform, text, link),
            "platforms": [wire],
            "mediaUrls": media_urls,
            "idempotencyKey": idempotency_key,
        }
        if platform == "instagram" and first_comment:
            body["firstComment"] = {"comment": first_comment}
        if platform == "gbp" and link:
            body["gmbOptions"] = {"callToAction": {"actionType": "learn_more", "url": link}}
        try:
            response = await self._send("POST", "/api/post", profile_key, body)
        except FetchError as exc:
            if exc.code in NEVER_SENT:
                raise _unavailable() from None
            raise AggregatorInDoubt() from None
        status = response.status
        if 300 <= status < 400 or status == 408 or status >= 500:
            raise AggregatorInDoubt()
        if status in (401, 403):
            raise AggregatorError("aggregator_auth", True)
        if status == 429:
            raise AggregatorError("rate_limited", True)
        data = _json(response)
        if 400 <= status < 500:
            errors = data.get("errors") if isinstance(data, dict) else None
            first = errors[0] if isinstance(errors, list) and errors else None
            code = first.get("code") if isinstance(first, dict) else None
            mapped = ERROR_CODES.get(code) if isinstance(code, int) else None
            raise AggregatorError(mapped or "platform_rejected", False)
        remote_id = data.get("id") if isinstance(data, dict) else None
        ok = 200 <= status < 300 and isinstance(data, dict) and data.get("status") == "success"
        if not ok or not isinstance(remote_id, str) or not REMOTE_ID_RE.fullmatch(remote_id):
            raise AggregatorInDoubt()
        entries = data.get("postIds")
        entry = next(
            (
                e
                for e in (entries if isinstance(entries, list) else [])
                if isinstance(e, dict) and e.get("platform") == wire
            ),
            None,
        )
        return AggregatorPost(remote_id, _url(entry.get("postUrl")) if entry else None)

    async def post_analytics(
        self, profile_key: str, *, platform: Platform, remote_id: str
    ) -> dict[str, int | None]:
        """One post's metrics by PostMetrics field name; None where the value is missing or odd.
        A read, so a lost answer is just unavailable."""
        wire = WIRE[platform]
        body = {"id": remote_id, "platforms": [wire]}
        try:
            response = await self._send("POST", "/api/analytics/post", profile_key, body)
        except FetchError:
            raise _unavailable() from None
        status = response.status
        if status in (401, 403):
            raise AggregatorError("aggregator_auth", True)
        if status == 429:
            raise AggregatorError("rate_limited", True)
        if 300 <= status < 400 or status == 408 or status >= 500:
            raise _unavailable()
        data = _json(response)
        if 400 <= status < 500:
            errors = data.get("errors") if isinstance(data, dict) else None
            first = errors[0] if isinstance(errors, list) and errors else None
            code = first.get("code") if isinstance(first, dict) else None
            disconnected = type(code) is int and code == 156
            raise AggregatorError(
                "account_disconnected" if disconnected else "metrics_unavailable", False
            )
        entry = data.get(wire) if isinstance(data, dict) else None
        analytics = entry.get("analytics") if isinstance(entry, dict) else None
        ok = isinstance(data, dict) and data.get("status") == "success"
        if not 200 <= status < 300 or not ok or not isinstance(analytics, dict):
            raise _unavailable()
        return {
            field: next((v for n in names if (v := _metric(analytics.get(n))) is not None), None)
            for field, names in METRIC_FIELDS.items()
        }

    async def recent_posts(self, profile_key: str, platform: Platform) -> list[RecentPost]:
        """The latest posts on the account, newest first."""
        wire = WIRE[platform]
        path = f"/api/history/{wire}?limit={RECENT_POSTS}"
        try:
            response = await self._send("GET", path, profile_key, None, max_bytes=RECENT_MAX_BYTES)
        except FetchError:
            raise _unavailable() from None
        status = response.status
        if status in (401, 403):
            raise AggregatorError("aggregator_auth", True)
        if status == 429:
            raise AggregatorError("rate_limited", True)
        if 300 <= status < 400 or status == 408 or status >= 500:
            raise _unavailable()
        data = _json(response)
        if 400 <= status < 500:
            errors = data.get("errors") if isinstance(data, dict) else None
            first = errors[0] if isinstance(errors, list) and errors else None
            code = first.get("code") if isinstance(first, dict) else None
            disconnected = type(code) is int and code == 156
            raise AggregatorError(
                "account_disconnected" if disconnected else "posts_unavailable", False
            )
        posts = data.get("posts") if isinstance(data, dict) else None
        if not isinstance(data, dict) or data.get("status") != "success":
            raise _unavailable()
        if not isinstance(posts, list):
            raise _unavailable()
        found = {p.remote_id: p for p in map(_recent, posts[:RECENT_POSTS]) if p is not None}
        return list(found.values())

    async def delete(self, profile_key: str, *, platform: Platform, remote_id: str) -> None:
        """Removes one live post from `platform` (FR-H6); a lost answer is unavailable, so the
        caller keeps the post live and the user can try again."""
        body = {"id": remote_id, "platforms": [WIRE[platform]]}
        try:
            response = await self._send("DELETE", "/api/post", profile_key, body, DELETE_TIMEOUT)
        except FetchError:
            raise _unavailable() from None
        status = response.status
        if status in (401, 403):
            raise AggregatorError("aggregator_auth", True)
        if status == 429:
            raise AggregatorError("rate_limited", True)
        if 300 <= status < 400 or status == 408 or status >= 500:
            raise _unavailable()
        data = _json(response)
        if 400 <= status < 500:
            errors = data.get("errors") if isinstance(data, dict) else None
            first = errors[0] if isinstance(errors, list) and errors else None
            code = first.get("code") if isinstance(first, dict) else None
            disconnected = type(code) is int and code == 156
            raise AggregatorError(
                "account_disconnected" if disconnected else "delete_rejected", False
            )
        if not isinstance(data, dict) or data.get("status") != "success":
            raise _unavailable()
