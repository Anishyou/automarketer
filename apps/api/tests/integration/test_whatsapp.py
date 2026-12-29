"""WhatsApp (FR-N1, FR-G7): a member's confirmed number, the approvals it gets, photo requests."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.providers.messenger.base import Message, Messenger, MessengerError
from app.providers.messenger.fake import FakeMessenger
from app.services.approval import digest
from tests.helpers import as_, seed_post, sql
from tests.integration.test_approval_links import Member, Rig
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_calendar import rows
from tests.integration.test_digest import (
    BLOCK,
    Outbox,
    isolate,
    needs_review,
    rig,
    run_digest,
    storage,
)
from tests.integration.test_photo_requests_api import Env, code, env

__all__ = ["env", "isolate", "rig", "storage"]

PHONE = "+33612345678"
OTHER = "+33687654321"


class Down(Messenger):
    """Fails while `fails` lasts, then keeps what it sent."""

    def __init__(self, fails: int) -> None:
        self.fails = fails
        self.sent: list[Message] = []

    async def send(self, message: Message) -> None:
        if self.fails:
            self.fails -= 1
            raise MessengerError("WhatsApp send failed: http_500")
        self.sent.append(message)


class Phone:
    """The signed-in member's number, through the API."""

    def __init__(self, client: httpx.AsyncClient, app: Any, workspace_id: Any, token: str) -> None:
        self.client, self.app, self.token = client, app, token
        self.url = f"/v1/workspaces/{workspace_id}/whatsapp"
        self.messenger = FakeMessenger()
        app.state.messenger = self.messenger

    async def get(self) -> dict[str, Any]:
        r = await self.client.get(self.url, headers=as_(self.token))
        assert r.status_code == 200, r.text
        found: dict[str, Any] = r.json()
        return found

    async def put(self, phone: str) -> httpx.Response:
        return await self.client.put(self.url, json={"phone": phone}, headers=as_(self.token))

    async def confirm(self, given: str) -> httpx.Response:
        return await self.client.post(
            f"{self.url}/confirm", json={"code": given}, headers=as_(self.token)
        )

    def code(self) -> str:
        return self.messenger.sent[-1].params[0]

    async def connect(self, phone: str = PHONE) -> None:
        assert (await self.put(phone)).status_code == 200
        assert (await self.confirm(self.code())).status_code == 200


@pytest.fixture
def phone(env: Env) -> Phone:
    return Phone(env.client, env.app, env.ws.id, env.session)


def wrong(right: str) -> str:
    return "000000" if right != "000000" else "111111"


class TestFR_G7_Number:
    async def test_fr_g7_a_number_counts_once_its_code_is_typed(self, phone: Phone) -> None:
        assert await phone.get() == {"available": True, "phone": None, "waiting_for": None}
        r = await phone.put("+33 6 12 34 56 78")
        assert r.json() == {"available": True, "phone": None, "waiting_for": PHONE}
        (sent,) = phone.messenger.sent
        assert (sent.to, sent.template, sent.links) == (PHONE, "code", sent.params)
        r = await phone.confirm(wrong(phone.code()))
        assert (r.status_code, code(r)) == (422, "wrong_code")
        assert (await phone.get())["phone"] is None
        r = await phone.confirm(phone.code())
        assert r.json() == {"available": True, "phone": PHONE, "waiting_for": None}
        # A code works once.
        r = await phone.confirm(phone.code())
        assert (r.status_code, code(r)) == (409, "code_expired")

    async def test_fr_g7_a_code_ends_after_five_wrong_ones(self, phone: Phone) -> None:
        await phone.put(PHONE)
        for _ in range(5):
            assert (await phone.confirm(wrong(phone.code()))).status_code == 422
        r = await phone.confirm(phone.code())
        assert (r.status_code, code(r)) == (409, "code_expired")

    async def test_fr_g7_a_code_ends_after_ten_minutes(self, phone: Phone, env: Env) -> None:
        await phone.put(PHONE)
        await env.db.execute(
            text(
                "UPDATE memberships SET whatsapp_check = jsonb_set(whatsapp_check,"
                " '{expires_at}', to_jsonb(CAST(:at AS text))) WHERE whatsapp_check IS NOT NULL"
            ),
            {"at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()},
        )
        r = await phone.confirm(phone.code())
        assert (r.status_code, code(r)) == (409, "code_expired")

    async def test_fr_g7_a_connected_number_stays_until_the_new_one_is_confirmed(
        self, phone: Phone
    ) -> None:
        await phone.connect()
        await phone.put(OTHER)
        assert await phone.get() == {"available": True, "phone": PHONE, "waiting_for": OTHER}
        await phone.confirm(phone.code())
        assert (await phone.get())["phone"] == OTHER
        r = await phone.client.delete(phone.url, headers=as_(phone.token))
        assert r.status_code == 204
        assert await phone.get() == {"available": True, "phone": None, "waiting_for": None}

    async def test_fr_g7_codes_are_limited_per_day(self, phone: Phone) -> None:
        for _ in range(5):
            assert (await phone.put(PHONE)).status_code == 200
        r = await phone.put(OTHER)  # another number doesn't help
        assert (r.status_code, code(r)) == (429, "rate_limited")
        assert len(phone.messenger.sent) == 5

    async def test_fr_g7_a_failed_send_and_no_whatsapp_say_so(self, phone: Phone) -> None:
        phone.app.state.messenger = Down(1)
        r = await phone.put(PHONE)
        assert (r.status_code, code(r)) == (502, "message_failed")
        assert (await phone.get())["waiting_for"] is None
        phone.app.state.messenger = None
        r = await phone.put(PHONE)
        assert (r.status_code, code(r)) == (409, "whatsapp_unavailable")
        assert (await phone.get())["available"] is False

    async def test_fr_g7_a_number_needs_its_country_code(self, phone: Phone) -> None:
        r = await phone.put("06 12 34 56 78")
        assert (r.status_code, code(r)) == (422, "validation_error")


class TestFR_N1:
    async def test_fr_n1_a_photo_request_goes_out_on_whatsapp(self, env: Env, phone: Phone) -> None:
        r = await env.create(email=None, phone="+33 6 12 34 56 78", pin=True)
        assert r.status_code == 201, r.text
        token = r.json()["url"].rsplit("/p/", 1)[1]
        (sent,) = phone.messenger.sent
        until = datetime.fromisoformat(r.json()["expires_at"])
        assert sent == Message(
            to=PHONE,
            template="photo_request",
            params=(env.ws.name, "Nori Kitchen", f"{until.day} {until:%b}"),
            links=(token,),
        )
        assert env.email.sent == []
        assert (await env.row("phone"), await env.row("email")) == (PHONE, None)
        assert (await env.client.get(f"/v1/photo-requests/{token}")).status_code == 200

    @pytest.mark.parametrize("given", [{"phone": PHONE}, {"email": None}])
    async def test_fr_n1_a_request_goes_to_one_place(
        self, env: Env, phone: Phone, given: dict[str, Any]
    ) -> None:
        r = await env.create(**given)
        assert (r.status_code, code(r)) == (422, "validation_error")

    async def test_fr_n1_a_message_that_fails_leaves_no_request(
        self, env: Env, phone: Phone
    ) -> None:
        env.app.state.messenger = Down(1)
        r = await env.create(email=None, phone=PHONE)
        assert (r.status_code, code(r)) == (502, "message_failed")
        env.app.state.messenger = None
        r = await env.create(email=None, phone=PHONE)
        assert (r.status_code, code(r)) == (409, "whatsapp_unavailable")
        count = await env.db.scalar(text("SELECT count(*) FROM photo_requests"))
        assert count == 0

    async def test_fr_n1_one_number_gets_at_most_five_messages_a_day(
        self, env: Env, phone: Phone
    ) -> None:
        for _ in range(5):
            assert (await env.create(email=None, phone=PHONE)).status_code == 201
        r = await env.create(email=None, phone=PHONE)
        assert (r.status_code, code(r)) == (429, "rate_limited")
        assert (await env.create(email=None, phone=OTHER)).status_code == 201


async def on_whatsapp(rig: Rig, member: Member, *, emails: bool = True) -> None:
    await sql(
        rig.engine,
        "UPDATE memberships SET whatsapp = :p, approval_emails = :e WHERE user_id = :u",
        p=PHONE,
        e=emails,
        u=member.id,
    )


async def links_of(rig: Rig, job_id: uuid.UUID, channel: str) -> list[dict[str, Any]]:
    return await rows(
        rig.engine,
        "SELECT * FROM approval_links WHERE job_id = :j AND channel = :c ORDER BY sent_at",
        j=job_id,
        c=channel,
    )


class TestFR_G7_Approvals:
    async def test_fr_g7_each_post_comes_as_a_message_whose_buttons_decide(
        self, rig: Rig, storage: Any
    ) -> None:
        engine, ws = rig.engine, rig.c.workspace_id
        member = await rig.member("editor")
        await on_whatsapp(rig, member)
        first = await seed_post(engine, ws, status="needs_review", starts_in=timedelta(days=1))
        await seed(rig.c, first.brand_id, profile(name="Nori Kitchen"))
        second = await needs_review(engine, ws, first.brand_id, starts_in=timedelta(days=2))
        await needs_review(engine, ws, first.brand_id, starts_in=timedelta(days=3), flags=BLOCK)
        outbox, messenger = Outbox(), FakeMessenger()
        job = await run_digest(rig, outbox, storage, [first.brand_id], messenger=messenger)
        assert job["result"] == {
            "outcome": "sent",
            "emails": 1,
            "messages": 2,
            "posts": 2,
            "blocked": 1,
        }
        with_photo, without = messenger.sent
        assert [m.to for m in messenger.sent] == [PHONE, PHONE]
        assert (with_photo.template, without.template) == ("approval", "approval_text")
        assert with_photo.image_url and without.image_url is None
        assert with_photo.params[0] == "Nori Kitchen"
        assert first.texts["instagram"][:20] in with_photo.params[3]
        # The message's own links, apart from the email's.
        found = {t.split(".")[0] for m in messenger.sent for t in m.links}
        stored = await links_of(rig, job["id"], "whatsapp")
        assert {row["id"].hex for row in stored} == found
        assert not found & {r["id"].hex for r in await links_of(rig, job["id"], "email")}

        approve, _ = with_photo.links
        _, skip = without.links
        assert (await rig.tap(approve)).json()["state"] == "approved"
        assert (await rig.tap(skip)).json()["state"] == "skipped"
        assert (await rig.undo(skip)).json()["state"] == "undone"
        events = await rows(
            engine,
            "SELECT kind, channel, actor_id FROM review_events WHERE post_id IN (:a, :b)"
            " ORDER BY id",
            a=first.post_id,
            b=second.post_id,
        )
        assert [(e["kind"], e["channel"]) for e in events] == [
            ("approve", "whatsapp"),
            ("skip", "whatsapp"),
            ("undo", "whatsapp"),
        ]
        assert {e["actor_id"] for e in events} == {member.id}

    async def test_nfr_r1_a_retry_sends_only_the_messages_that_failed(
        self, rig: Rig, storage: Any
    ) -> None:
        member = await rig.member("editor")
        await on_whatsapp(rig, member, emails=False)
        first = await rig.post(asset=False)
        await rig.post(asset=False, brand_id=first.brand_id, starts_in=timedelta(days=3))
        outbox, messenger = Outbox(), Down(1)
        job = await run_digest(rig, outbox, storage, [first.brand_id], messenger=messenger)
        assert (job["status"], len(messenger.sent)) == ("queued", 1)
        await sql(rig.engine, "UPDATE jobs SET run_after = now() WHERE id = :i", i=job["id"])
        job = await run_digest(
            rig, outbox, storage, [first.brand_id], messenger=messenger, job_id=job["id"]
        )
        assert (job["status"], job["result"]["messages"]) == ("succeeded", 1)
        assert len({m.links for m in messenger.sent}) == 2
        assert outbox.attempts == []  # this member has the emails off

    async def test_fr_g7_without_whatsapp_everything_goes_by_email(
        self, rig: Rig, storage: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        member = await rig.member("editor")
        await on_whatsapp(rig, member)
        post = await rig.post(asset=False)
        monkeypatch.setattr("app.workers.handlers.digest.build_messenger", lambda _: None)
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [post.brand_id])
        assert (job["result"]["emails"], job["result"]["messages"]) == (1, 0)

    async def test_fr_g7_a_viewer_gets_no_message(self, rig: Rig, storage: Any) -> None:
        await on_whatsapp(rig, await rig.member("viewer"))
        post = await rig.post(asset=False)
        messenger = FakeMessenger()
        await run_digest(rig, Outbox(), storage, [post.brand_id], messenger=messenger)
        assert messenger.sent == []

    async def test_fr_g7_the_links_on_a_number_end_when_it_is_disconnected(
        self, rig: Rig, storage: Any
    ) -> None:
        member = await rig.member("editor")
        await on_whatsapp(rig, member)
        post = await rig.post(asset=False)
        messenger, outbox = FakeMessenger(), Outbox()
        job = await run_digest(rig, outbox, storage, [post.brand_id], messenger=messenger)
        r = await rig.client.delete(
            f"/v1/workspaces/{rig.c.workspace_id}/whatsapp", headers=as_(member.session)
        )
        assert r.status_code == 204
        (message,) = messenger.sent
        r = await rig.tap(message.links[0])
        assert (r.status_code, code(r)) == (404, "approval_link_not_found")
        assert len(await links_of(rig, job["id"], "email")) == 1  # the email's still works
        audit = await rows(
            rig.engine,
            "SELECT action FROM audit_events WHERE workspace_id = :w",
            w=rig.c.workspace_id,
        )
        assert [a["action"] for a in audit] == ["whatsapp.disconnected"]

    async def test_fr_g7_someone_who_may_no_longer_approve_loses_the_number(self, rig: Rig) -> None:
        member, owner = await rig.member("editor"), await rig.c.sign_in("owner")
        await on_whatsapp(rig, member)
        query = "SELECT id, whatsapp FROM memberships WHERE user_id = :u"
        (row,) = await rows(rig.engine, query, u=member.id)
        for role, kept in (("admin", True), ("viewer", False)):
            r = await rig.client.patch(
                f"/v1/memberships/{row['id']}", json={"role": role}, headers=as_(owner)
            )
            assert r.status_code == 200, r.text
            (now,) = await rows(rig.engine, query, u=member.id)
            assert (now["whatsapp"] is not None) is kept


def test_fr_g7_a_long_caption_is_cut_after_a_word() -> None:
    said = digest.shorten("word " * 300, 600)
    assert len(said) <= 600 and said.endswith("word…")
    assert digest.shorten("Two\n\nlines", 600) == "Two lines"
    assert len(digest.shorten("x" * 700, 600)) == 600
