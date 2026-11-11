"""The signed approval link token (FR-G7, req 7): bound to its link, action, post version and
expiry; every bad token is the same 404. Tokens go through the public tap route."""

import hmac
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest

from tests.conftest import Committed
from tests.helpers import sql
from tests.integration.test_approval_links import OTHER_KEY, Link, Rig, open_rig, sign


@pytest.fixture
async def rig(committed: Committed, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Rig]:
    async with open_rig(committed, monkeypatch) as r:
        yield r


def not_found(r: Any) -> dict[str, Any]:
    assert r.status_code == 404, r.text
    body: dict[str, Any] = dict(r.json()["error"])
    body.pop("request_id", None)
    assert body["code"] == "approval_link_not_found"
    assert body["message"] == "This link doesn't work."
    return body


def bad_tokens(link: Link) -> dict[str, str]:
    good = link.approve
    hex_id, _, sig = good.split(".")
    swapped = "A" if sig[0] != "A" else "B"
    unknown = uuid.uuid4()
    return {
        "action_letter": f"{hex_id}.s.{sig}",
        "signature_character": f"{hex_id}.a.{swapped}{sig[1:]}",
        "non_ascii_signature": f"{hex_id}.a.é{sig[1:]}",
        "129_characters": (good + "x" * 129)[:129],
        "two_parts": f"{hex_id}.a",
        "four_parts": f"{good}.a",
        "not_hex": f"{'z' * 32}.a.{sig}",
        "unknown_id": sign(unknown, "a", link.post_version, link.expires_at),
        "other_key": sign(link.id, "a", link.post_version, link.expires_at, key=OTHER_KEY),
    }


class TestFR_G7_Token:
    async def test_fr_g7_3_every_bad_token_is_the_same_404(self, rig: Rig) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        bodies = {}
        for name, token in bad_tokens(link).items():
            if name == "129_characters":
                assert len(token) == 129
            bodies[name] = not_found(await rig.tap(token))
            not_found(await rig.undo(token))
        assert len({repr(b) for b in bodies.values()}) == 1, bodies
        assert (await rig.post_row(post.post_id))["status"] == "needs_review"
        assert await rig.events(post.post_id) == []
        # The good token still works after all of that.
        ok = await rig.tap(link.approve)
        assert ok.status_code == 200, ok.text
        assert ok.json()["state"] == "approved"

    async def test_fr_g7_3_changing_the_rows_version_or_expiry_invalidates_the_token(
        self, rig: Rig
    ) -> None:
        post = await rig.post()
        moved = await rig.link(post, await rig.member())
        await sql(
            rig.engine, "UPDATE approval_links SET post_version = 2 WHERE id = :i", i=moved.id
        )
        not_found(await rig.tap(moved.approve))
        relinked = Link(moved.id, 2, moved.expires_at)
        assert (await rig.tap(relinked.skip)).status_code != 404

        later = await rig.link(post, await rig.member())
        await sql(
            rig.engine,
            "UPDATE approval_links SET expires_at = expires_at + interval '1 day' WHERE id = :i",
            i=later.id,
        )
        not_found(await rig.tap(later.approve))

    async def test_fr_g7_3_compares_with_compare_digest_on_bytes(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        post = await rig.post()
        link = await rig.link(post, await rig.member())
        real = hmac.compare_digest
        calls: list[tuple[type, type]] = []

        def spy(a: Any, b: Any) -> bool:
            calls.append((type(a), type(b)))
            if not (isinstance(a, bytes) and isinstance(b, bytes)):
                raise AssertionError("compare_digest called on str")
            return real(a, b)

        monkeypatch.setattr(hmac, "compare_digest", spy)
        r = await rig.tap(link.approve)
        assert r.status_code == 200, r.text
        assert calls, "the signature was not compared with hmac.compare_digest"
        assert set(calls) == {(bytes, bytes)}
