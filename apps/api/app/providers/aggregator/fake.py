"""FakeAggregator (FR-H8): an in-process server for the aggregator contract, behind a
MockTransport, so fake mode and tests never touch the network. Tests script it through
`linked`, `analytics`, `fail_next` and `fail_after_record`, and read
`deleted` and `deleted_profiles`."""

import hashlib
import json
import re
import socket
import uuid
from typing import Any

from app.core.safe_http import MockTransport, Request, Response
from app.domain.social_accounts import SOCIAL_PLATFORMS, SocialPlatform
from app.domain.strategy import PLATFORM_NAMES
from app.providers.aggregator.client import FROM_WIRE, WIRE

FAKE_HOST = "aggregator.fake.invalid"
FAKE_URL = f"https://{FAKE_HOST}"
FAKE_IP = "93.184.216.34"
FAKE_API_KEY = "fake-aggregator-api-key"  # noqa: S105
FAKE_PRIVATE_KEY = "fake-aggregator-private-key"
FAKE_DOMAIN = "automarketer"
FAKE_KEY_RE = re.compile(r"fake-profile-[0-9a-f]+")
FAKE_POST_RE = re.compile(r"fake-post-[0-9a-f]{16}")
DEFAULT_ANALYTICS: dict[str, Any] = {
    "impressionsCount": 100,
    "reachCount": 80,
    "likeCount": 10,
    "commentsCount": 2,
    "sharesCount": 1,
    "savedCount": 1,
    "clicksCount": 5,
}
# What an account posted before AutoMarketer (FR-N3), newest first: caption, likes, comments.
DEFAULT_HISTORY: list[tuple[str, int, int]] = [
    ("Broth on since 5am 🍜 Come and see us for lunch. #ramen #norikitchen", 96, 12),
    ("Meet Aiko, who folds every gyoza by hand 🥟 #norikitchen #gyoza", 141, 23),
    ("Rain outside, steam inside. Counter seats are open tonight. #ramen", 58, 4),
    ("New on the menu: yuzu miso ramen 🍋 Only while the yuzu lasts. #ramen #norikitchen", 120, 18),
    ("Noodles, rolled this morning. That's the post. #norikitchen", 88, 9),
]
NOT_LINKED = 156
UNAUTHORIZED = 102


def _error(status: int, wire: str, code: int, message: str) -> Response:
    errors = [{"platform": wire, "code": code, "message": message}]
    return Response(status, json={"status": "error", "errors": errors})


def _scripted(item: Response | Exception) -> Response:
    if isinstance(item, Exception):
        raise item
    return item


def _history() -> list[dict[str, Any]]:
    return [
        {
            "id": f"fake-history-{i}",
            "post": caption,
            "postUrl": f"https://social.fake.invalid/instagram/fake-history-{i}",
            "created": f"2026-10-{20 - i:02}T11:00:00Z",
            "mediaType": "IMAGE",
            "likeCount": likes,
            "commentsCount": comments,
        }
        for i, (caption, likes, comments) in enumerate(DEFAULT_HISTORY)
    ]


class FakeAggregator:
    def __init__(self) -> None:
        # profile key -> platform -> handle, read on every request; an absent key has all three.
        self.linked: dict[str, dict[SocialPlatform, str]] = {}
        self.posts: dict[str, dict[str, Any]] = {}  # idempotencyKey -> the first response
        self.analytics: dict[str, dict[str, Any]] = {}  # post id -> analytics, else the default
        self.history: dict[str, list[dict[str, Any]]] = {}  # profile key -> posts, else default
        self.deleted: list[str] = []  # post ids, in order; stateless like analytics
        self.deleted_profiles: list[str] = []  # profile keys, in order
        self.requests: list[Request] = []
        # Each item answers one request: fail_next instead of handling it (nothing recorded),
        # fail_after_record after handling it (accepted, then the answer is lost).
        self.fail_next: list[Response | Exception] = []
        self.fail_after_record: list[Response | Exception] = []
        self.transport = MockTransport(self._handle)

    async def resolver(self, host: str, port: int) -> list[str]:
        if host == FAKE_HOST:
            return [FAKE_IP]
        raise socket.gaierror(host)

    def _handle(self, request: Request) -> Response:
        if self.fail_next:
            return _scripted(self.fail_next.pop(0))
        response = self._answer(request)
        if self.fail_after_record:
            return _scripted(self.fail_after_record.pop(0))
        return response

    def _linked(self, key: str) -> dict[SocialPlatform, str]:
        if key in self.linked:
            return self.linked[key]
        return {p: f"{p}-{key[-6:]}" for p in SOCIAL_PLATFORMS}

    def _answer(self, request: Request) -> Response:
        self.requests.append(request)
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        platforms = body.get("platforms") or [""]
        wire = platforms[0] if isinstance(platforms, list) else ""
        if request.headers.get("authorization") != f"Bearer {FAKE_API_KEY}":
            return _error(401, wire, UNAUTHORIZED, "The API key is not valid.")
        path = request.url.path
        if (request.method, path) == ("POST", "/api/profiles/profile"):
            key = f"fake-profile-{uuid.uuid4().hex}"
            title = body.get("title")
            ref = f"fake-ref-{key[-12:]}"
            return Response(
                200,
                json={"status": "success", "profileKey": key, "refId": ref, "title": title},
            )
        if (request.method, path) == ("POST", "/api/profiles/generateJWT"):
            jwt = f"fake-jwt-{uuid.uuid4().hex[:12]}"
            return Response(200, json={"status": "success", "token": jwt, "url": body["redirect"]})
        key = request.headers.get("profile-key", "")
        named = FROM_WIRE.get(wire)
        name = PLATFORM_NAMES[named] if named is not None else wire or "The platform"
        not_linked = f"{name} is not linked for this profile."
        if not FAKE_KEY_RE.fullmatch(key):
            return _error(400, wire, NOT_LINKED, not_linked)
        if (request.method, path) == ("DELETE", "/api/profiles"):
            self.deleted_profiles.append(key)
            return Response(200, json={"status": "success"})
        linked = self._linked(key)
        if (request.method, path) == ("GET", "/api/user"):
            return Response(
                200,
                json={
                    "activeSocialAccounts": [WIRE[p] for p in linked],
                    "displayNames": [
                        {"platform": WIRE[p], "username": h} for p, h in linked.items()
                    ],
                },
            )
        if (request.method, path) == ("POST", "/api/post"):
            platform = FROM_WIRE.get(wire)
            if platform is None or platform not in linked:
                return _error(400, wire, NOT_LINKED, not_linked)
            idempotency_key = str(body.get("idempotencyKey"))
            if idempotency_key not in self.posts:
                remote_id = "fake-post-" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:16]
                entry = {
                    "platform": wire,
                    "status": "success",
                    "id": remote_id,
                    "postUrl": f"https://social.fake.invalid/{wire}/{remote_id}",
                }
                self.posts[idempotency_key] = {
                    "status": "success",
                    "id": remote_id,
                    "postIds": [entry],
                }
            return Response(200, json=self.posts[idempotency_key])
        if (request.method, path) == ("POST", "/api/analytics/post"):
            platform = FROM_WIRE.get(wire)
            if platform is None or platform not in linked:
                return _error(400, wire, NOT_LINKED, not_linked)
            post_id = body.get("id")
            if not isinstance(post_id, str) or not FAKE_POST_RE.fullmatch(post_id):
                return _error(404, wire, 404, "Post not found.")
            analytics = self.analytics.get(post_id, DEFAULT_ANALYTICS)
            return Response(
                200,
                json={
                    "status": "success",
                    "id": post_id,
                    wire: {"id": post_id, "analytics": analytics},
                },
            )
        if request.method == "GET" and path.startswith("/api/history/"):
            wire = path.removeprefix("/api/history/")
            if FROM_WIRE.get(wire) not in linked:
                return _error(400, wire, NOT_LINKED, "The platform is not linked.")
            return Response(
                200, json={"status": "success", "posts": self.history.get(key, _history())}
            )
        if (request.method, path) == ("DELETE", "/api/post"):
            platform = FROM_WIRE.get(wire)
            if platform is None or platform not in linked:
                return _error(400, wire, NOT_LINKED, not_linked)
            post_id = body.get("id")
            if not isinstance(post_id, str) or not FAKE_POST_RE.fullmatch(post_id):
                return _error(404, wire, 404, "Post not found.")
            self.deleted.append(post_id)
            return Response(200, json={"status": "success", "id": post_id})
        return _error(404, wire, 404, "Unknown endpoint.")
