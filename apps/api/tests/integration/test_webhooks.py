"""Webhooks (FR-G6): add, list, test and remove an address, the events that queue a delivery, and
the signed delivery itself with its retries."""

import hashlib
import hmac
import json
import re
import uuid
from collections.abc import AsyncIterator
from functools import partial
from typing import Any

import httpx
import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.webhooks import webhook_client
from app.core.safe_http import SafeHttpClient
from app.domain.webhooks import Webhook, secret_aad
from app.main import app
from app.services import webhooks
from app.workers.handlers import webhook_delivery
from tests.conftest import Committed
from tests.helpers import SignIn, add_job, as_, job_row, make_worker, queue_cls, seed_post, sql
from tests.integration.test_crawl_job import other_workspace
from tests.integration.test_publish_notices import isolate, storage  # noqa: F401  (fixtures)
from tests.integration.test_publishing import Rig as Publishing
from tests.integration.test_publishing import claimed, publish_error

URL = "https://hooks.example.com/catch/s3cret-path"
EVENTS = ["post.needs_review", "post.failed"]


class Receiver:
    """The customer's server: keeps every request and answers with the next status."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answers: list[int | Exception] = []
        self.address = "93.184.216.34"
        self.headers: dict[str, str] = {}

    async def resolve(self, host: str, port: int) -> list[str]:
        return [self.address]

    def handle(self, request: httpx.Request) -> Response:
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else 200
        if isinstance(answer, Exception):
            raise answer
        return Response(answer, headers=self.headers)

    def client(self) -> SafeHttpClient:
        return SafeHttpClient(
            resolver=self.resolve,
            transport=httpx.MockTransport(self.handle),
            min_host_interval=0,
        )


@pytest.fixture
def receiver() -> Receiver:
    return Receiver()


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def signed_by(request: httpx.Request, secret: str) -> bool:
    """What the receiver does with X-AutoMarketer-Signature (docs/RUNBOOK.md)."""
    found = re.fullmatch(r"t=(\d+),v1=([0-9a-f]{64})", request.headers["X-AutoMarketer-Signature"])
    assert found
    signed = f"{found[1]}.".encode() + request.content
    return hmac.compare_digest(
        hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest(), found[2]
    )


class Hooks:
    def __init__(self, client: AsyncClient, workspace_id: uuid.UUID, token: str) -> None:
        self.client = client
        self.url = f"/v1/workspaces/{workspace_id}/webhooks"
        self.headers = as_(token)

    async def post(self, **body: Any) -> Response:
        return await self.client.post(
            self.url, json={"url": URL, "events": EVENTS} | body, headers=self.headers
        )

    async def create(self, **body: Any) -> dict[str, Any]:
        r = await self.post(**body)
        assert r.status_code == 201, r.text
        created: dict[str, Any] = r.json()
        return created

    async def items(self) -> list[dict[str, Any]]:
        r = await self.client.get(self.url, headers=self.headers)
        assert r.status_code == 200, r.text
        items: list[dict[str, Any]] = r.json()["items"]
        return items

    async def test(self, webhook_id: str) -> Response:
        return await self.client.post(f"/v1/webhooks/{webhook_id}/test", headers=self.headers)


@pytest.fixture
async def hooks(
    auth_client: AsyncClient, workspace: Any, sign_in: SignIn, receiver: Receiver
) -> Hooks:
    async def client() -> AsyncIterator[SafeHttpClient]:
        async with receiver.client() as http:
            yield http

    transport: Any = auth_client._transport
    transport.app.dependency_overrides[webhook_client] = client
    return Hooks(auth_client, workspace.id, await sign_in("admin"))


class TestManage:
    async def test_fr_g6_the_secret_is_shown_once_and_stored_encrypted(
        self, hooks: Hooks, db_session: AsyncSession, capsys: pytest.CaptureFixture[str]
    ) -> None:
        made = await hooks.create(events=[*EVENTS, "post.failed"])
        secret = made["secret"]
        assert re.fullmatch(r"whsec_[0-9a-f]{48}", secret)
        assert (made["url"], made["events"]) == (URL, EVENTS)
        assert (made["last_delivery_at"], made["last_status"]) == (None, None)
        row = (await db_session.execute(select(Webhook.__table__))).one()
        assert secret.encode() not in row.secret
        assert app.state.secret_box.decrypt(row.secret, secret_aad(row.id)) == secret
        listed = await hooks.client.get(hooks.url, headers=hooks.headers)
        assert "secret" not in listed.json()["items"][0]
        logged = capsys.readouterr().out
        assert "webhook_created" in logged
        assert secret not in logged and "s3cret-path" not in logged

    @pytest.mark.parametrize(
        "body",
        [
            {"url": "http://hooks.example.com"},
            {"url": "hooks.example.com"},
            {"url": "https://"},
            {"url": "https://user:pw@hooks.example.com"},
            {"url": "https://hooks.example.com:99999"},
            {"url": "https://hooks.example.com/" + "x" * 2000},
            {"events": []},
            {"events": ["post.deleted"]},
            {"secret": "mine"},
        ],
    )
    async def test_fr_g6_a_bad_address_or_event_is_422(self, hooks: Hooks, body: Any) -> None:
        assert (await hooks.post(**body)).status_code == 422

    async def test_fr_g6_a_workspace_can_have_ten(self, hooks: Hooks) -> None:
        for n in range(webhooks.MAX_WEBHOOKS):
            await hooks.create(url=f"{URL}/{n}")
        assert code(await hooks.post()) == (409, "too_many_webhooks")

    async def test_fr_g6_a_removed_one_is_gone_and_both_changes_are_in_the_audit_log(
        self, hooks: Hooks, db_session: AsyncSession
    ) -> None:
        made = await hooks.create()
        url = f"/v1/webhooks/{made['id']}"
        assert (await hooks.client.delete(url, headers=hooks.headers)).status_code == 204
        assert await hooks.items() == []
        assert code(await hooks.client.delete(url, headers=hooks.headers)) == (
            404,
            "webhook_not_found",
        )
        events = await db_session.execute(
            text(
                "SELECT action, details FROM audit_events WHERE action LIKE 'webhook%' ORDER BY id"
            )
        )
        assert [(e.action, e.details["host"]) for e in events] == [
            ("webhook.created", "hooks.example.com"),
            ("webhook.removed", "hooks.example.com"),
        ]


class TestSendTest:
    async def test_fr_g6_a_test_is_signed_and_its_answer_kept(
        self, hooks: Hooks, receiver: Receiver
    ) -> None:
        made = await hooks.create()
        r = await hooks.test(made["id"])
        assert (r.status_code, r.json()) == (200, {"delivered": True, "status": 200})
        (request,) = receiver.requests
        assert request.method == "POST"
        assert request.headers["Content-Type"] == "application/json"
        assert request.headers["X-AutoMarketer-Event"] == "webhook.test"
        assert signed_by(request, made["secret"])
        assert not signed_by(request, "whsec_other")
        assert json.loads(request.content)["type"] == "webhook.test"
        (item,) = await hooks.items()
        assert item["last_status"] == 200
        assert item["last_delivery_at"] is not None

    @pytest.mark.parametrize(
        ("answer", "status"), [(500, 500), (302, 302), (httpx.ConnectError("no"), None)]
    )
    async def test_fr_g6_a_failed_test_says_what_answered(
        self, hooks: Hooks, receiver: Receiver, answer: Any, status: int | None
    ) -> None:
        receiver.answers = [answer]
        made = await hooks.create()
        r = await hooks.test(made["id"])
        assert (r.status_code, r.json()) == (200, {"delivered": False, "status": status})
        (item,) = await hooks.items()
        assert item["last_status"] == status
        assert item["last_delivery_at"] is not None

    async def test_fr_g6_the_same_address_twice_is_409(self, hooks: Hooks) -> None:
        await hooks.create()
        assert code(await hooks.post(events=["post.published"])) == (409, "webhook_exists")

    async def test_fr_g6_the_answers_body_does_not_matter(
        self, hooks: Hooks, receiver: Receiver
    ) -> None:
        receiver.headers = {"Content-Encoding": "br", "Content-Length": "99999999"}
        made = await hooks.create()
        assert (await hooks.test(made["id"])).json()["delivered"] is True

    async def test_nfr_s7_ten_tests_a_minute(self, hooks: Hooks) -> None:
        made = await hooks.create()
        answers = [(await hooks.test(made["id"])).status_code for _ in range(11)]
        assert answers == [200] * 10 + [429]

    async def test_fr_g6_a_test_that_gets_through_switches_it_on_again(
        self, hooks: Hooks, receiver: Receiver, db_session: AsyncSession
    ) -> None:
        made = await hooks.create()
        assert made["off"] is False
        await db_session.execute(text("UPDATE webhooks SET failures = 50"))
        assert (await hooks.items())[0]["off"] is True
        receiver.answers = [500, 200]
        await hooks.test(made["id"])
        assert (await hooks.items())[0]["off"] is True
        await hooks.test(made["id"])
        assert (await hooks.items())[0]["off"] is False

    async def test_nfr_s3_an_address_inside_our_network_is_never_called(
        self, hooks: Hooks, receiver: Receiver
    ) -> None:
        receiver.address = "10.0.0.5"
        made = await hooks.create()
        assert (await hooks.test(made["id"])).json() == {"delivered": False, "status": None}
        assert receiver.requests == []


async def add_hook(c: Committed, events: list[str], workspace_id: uuid.UUID | None = None) -> Any:
    async with AsyncSession(c.engine, expire_on_commit=False) as s:
        user = await s.scalar(text("SELECT id FROM users ORDER BY id LIMIT 1"))
        return await webhooks.create(
            s,
            app.state.secret_box,
            workspace_id or c.workspace_id,
            user,
            f"{URL}/{uuid.uuid4().hex}",
            events,  # type: ignore[arg-type]
        )


async def deliveries(engine: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        found = await conn.execute(
            text("SELECT * FROM jobs WHERE type = 'webhook_delivery' ORDER BY id")
        )
        return [dict(r) for r in found.mappings()]


async def announce(c: Committed, post_id: uuid.UUID, event: str) -> int:
    async with AsyncSession(c.engine) as s:
        n = await webhooks.enqueue(s, post_id, event)  # type: ignore[arg-type]
        await s.commit()
        return n


class TestDelivery:
    @pytest.fixture(autouse=True)
    async def person(self, committed: Committed) -> None:
        await committed.sign_in("owner")

    async def test_fr_g6_only_addresses_of_the_workspace_that_want_the_event_get_a_job(
        self, committed: Committed
    ) -> None:
        wants, _ = await add_hook(committed, ["post.failed"])
        await add_hook(committed, ["post.published"])
        post = await seed_post(committed.engine, committed.workspace_id, status="failed")
        async with other_workspace(committed) as other:
            await add_hook(committed, ["post.failed"], other)
            assert await announce(committed, post.post_id, "post.failed") == 1
        (job,) = await deliveries(committed.engine)
        assert job["max_attempts"] == 12
        assert job["payload"]["webhook_id"] == str(wants.id)
        assert job["payload"]["data"]["post_id"] == str(post.post_id)
        assert job["payload"]["data"]["status"] == "failed"

    async def test_fr_g6_a_refused_delivery_is_tried_again_with_the_same_id(
        self, committed: Committed, receiver: Receiver
    ) -> None:
        engine = committed.engine
        hook, secret = await add_hook(committed, ["post.published"])
        post = await seed_post(engine, committed.workspace_id, status="published")
        await announce(committed, post.post_id, "post.published")
        (job,) = await deliveries(engine)
        receiver.answers = [503]
        async with receiver.client() as client:
            worker = make_worker(
                engine,
                handlers={"webhook_delivery": partial(webhook_delivery.run, client=client)},
            )
            assert await worker.run_once()
            row = await job_row(engine, job["id"])
            assert (row["status"], row["error"]["code"]) == ("queued", "webhook_failed")
            await sql(engine, "UPDATE jobs SET run_after = now() WHERE id = :i", i=job["id"])
            assert await worker.run_once()
        row = await job_row(engine, job["id"])
        assert (row["status"], row["result"]) == (
            "succeeded",
            {"outcome": "delivered", "status": 200},
        )
        first, second = receiver.requests
        assert first.content == second.content
        assert signed_by(second, secret)
        assert (
            first.headers["X-AutoMarketer-Delivery"]
            == second.headers["X-AutoMarketer-Delivery"]
            == str(job["id"])
        )
        body = json.loads(second.content)
        assert (body["id"], body["type"]) == (str(job["id"]), "post.published")
        assert body["workspace_id"] == str(committed.workspace_id)
        async with AsyncSession(engine) as s:
            assert await s.scalar(select(Webhook.last_status).where(Webhook.id == hook.id)) == 200

    async def test_fr_g6_a_delivery_to_a_removed_address_is_skipped(
        self, committed: Committed, receiver: Receiver
    ) -> None:
        await add_hook(committed, ["post.failed"])
        post = await seed_post(committed.engine, committed.workspace_id, status="failed")
        await announce(committed, post.post_id, "post.failed")
        await sql(committed.engine, "DELETE FROM webhooks")
        (job,) = await deliveries(committed.engine)
        async with receiver.client() as client:
            await make_worker(
                committed.engine,
                handlers={"webhook_delivery": partial(webhook_delivery.run, client=client)},
            ).run_once()
        assert (await job_row(committed.engine, job["id"]))["result"] == {"outcome": "skipped"}
        assert receiver.requests == []

    async def _deliver_once(self, c: Committed, receiver: Receiver) -> dict[str, Any]:
        """Queues a post.failed delivery and runs it once; its job row."""
        post = await seed_post(c.engine, c.workspace_id, status="failed")
        assert await announce(c, post.post_id, "post.failed") == 1
        job = (await deliveries(c.engine))[-1]
        async with receiver.client() as client:
            await make_worker(
                c.engine,
                handlers={"webhook_delivery": partial(webhook_delivery.run, client=client)},
            ).run_once()
        return await job_row(c.engine, job["id"])

    async def test_fr_g6_what_can_never_work_is_not_tried_again(
        self, committed: Committed, receiver: Receiver
    ) -> None:
        await add_hook(committed, ["post.failed"])
        receiver.address = "10.0.0.5"
        row = await self._deliver_once(committed, receiver)
        assert (row["status"], row["result"]) == (
            "succeeded",
            {"outcome": "failed", "code": "blocked_address"},
        )
        await sql(committed.engine, "UPDATE webhooks SET secret = 'x'")
        row = await self._deliver_once(committed, receiver)
        assert row["result"] == {"outcome": "failed", "code": "webhook_secret_unreadable"}

    async def test_fr_g6_an_address_that_keeps_failing_is_switched_off(
        self, committed: Committed, receiver: Receiver
    ) -> None:
        c = committed
        await add_hook(c, ["post.failed"])
        await sql(c.engine, "UPDATE webhooks SET failures = 49")
        receiver.answers = [500]
        row = await self._deliver_once(c, receiver)
        assert row["status"] == "queued"  # its next attempt finds the webhook off
        await sql(c.engine, "UPDATE jobs SET run_after = now()")
        async with receiver.client() as client:
            await make_worker(
                c.engine,
                handlers={"webhook_delivery": partial(webhook_delivery.run, client=client)},
            ).run_once()
        assert (await job_row(c.engine, row["id"]))["result"] == {"outcome": "skipped"}
        assert len(receiver.requests) == 1
        post = await seed_post(c.engine, c.workspace_id, status="failed")
        assert await announce(c, post.post_id, "post.failed") == 0

    async def test_fr_g6_deliveries_never_go_ahead_of_other_work(
        self, committed: Committed
    ) -> None:
        c = committed
        await add_hook(c, ["post.failed"])
        post = await seed_post(c.engine, c.workspace_id, status="failed")
        await announce(c, post.post_id, "post.failed")
        other = await add_job(c.engine, c.workspace_id)  # queued later
        ran: list[Any] = []

        async def run(ctx: Any, payload: Any) -> None:
            ran.append(ctx.job_id)

        worker = make_worker(c.engine, handlers={"noop": run, "webhook_delivery": run})
        await worker.run_once()
        await worker.run_once()
        assert ran == [other, (await deliveries(c.engine))[0]["id"]]

    async def test_fr_g6_a_problem_here_never_stops_the_posts_own_change(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await add_hook(committed, ["post.failed"])
        post = await seed_post(committed.engine, committed.workspace_id, status="publishing")

        async def broken(db: AsyncSession, **_: Any) -> None:
            await db.execute(text("SELECT nonsense"))

        monkeypatch.setattr(queue_cls(), "enqueue", broken)
        async with AsyncSession(committed.engine) as s:
            await s.execute(
                text("UPDATE posts SET status = 'failed' WHERE id = :i"), {"i": post.post_id}
            )
            assert await webhooks.enqueue(s, post.post_id, "post.failed") == 0
            await s.commit()
            status = await s.scalar(
                text("SELECT status FROM posts WHERE id = :i"), {"i": post.post_id}
            )
        assert status == "failed"


async def announced(c: Committed) -> list[tuple[str, str]]:
    jobs = await deliveries(c.engine)
    return [(j["payload"]["event"], j["payload"]["data"]["status"]) for j in jobs]


class TestEvents:
    """Each change that a workspace can ask about queues its event, once."""

    @pytest.fixture(autouse=True)
    async def every_event(self, committed: Committed) -> None:
        await committed.sign_in("owner")
        await add_hook(committed, ["post.needs_review", "post.published", "post.failed"])

    async def test_fr_g6_a_published_post(self, committed: Committed, storage: Any) -> None:  # noqa: F811
        rig = Publishing(committed, storage)
        await claimed(rig, platforms=("instagram", "facebook"))
        await rig.run_once()
        assert await announced(committed) == [("post.published", "published")]

    async def test_fr_g6_a_post_that_failed(self, committed: Committed, storage: Any) -> None:  # noqa: F811
        error = publish_error("account_suspended", "The account is suspended.", False)
        rig = Publishing(committed, storage, fail_before=[error])
        await claimed(rig)
        await rig.run_once()
        assert await announced(committed) == [("post.failed", "failed")]
        (job,) = await deliveries(committed.engine)
        assert job["payload"]["data"]["failure_reason"] == "The account is suspended."

    async def test_fr_g6_a_publish_that_was_cancelled(
        self,
        committed: Committed,
        storage: Any,  # noqa: F811
    ) -> None:
        rig = Publishing(committed, storage)
        _, job_id = await claimed(rig)
        await sql(rig.engine, "UPDATE jobs SET status = 'cancelled' WHERE id = :i", i=job_id)
        await rig.tick()
        assert await announced(committed) == [("post.failed", "failed")]
