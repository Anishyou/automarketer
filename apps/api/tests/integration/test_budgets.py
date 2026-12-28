"""The monthly budget (FR-L3), GET …/usage and the cost of a post (FR-L6)."""

import importlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.providers.registry import serving
from app.services import quotas
from tests.conftest import Committed
from tests.helpers import as_, sql
from tests.integration.test_calendar import Env, rows, scalar
from tests.integration.test_post_generation import Rig, add_slot, go
from tests.integration.test_review import (  # noqa: F401  (env and rig are fixtures)
    call,
    edit,
    env,
    ig,
    job_of,
    ready,
    rig,
    run_jobs,
    variant,
    with_photo,
)


async def spend(
    c: Committed, usd: str, *, slot_id: Any = None, at: str = "now()", ws: Any = None
) -> None:
    columns = "id, workspace_id, slot_id, provider, model, input_tokens, output_tokens, cost_usd"
    await sql(
        c.engine,
        f"INSERT INTO usage_records ({columns}, duration_ms, created_at)"  # noqa: S608
        f" VALUES (:i, :w, :s, 'fake', 'fake', 1, 1, :c, 1, {at})",
        i=uuid.uuid4(),
        w=ws or c.workspace_id,
        s=slot_id,
        c=Decimal(usd),
    )


def error_cls() -> Any:
    return importlib.import_module("app.core.errors").AppError


async def patch(e: Env, body: dict[str, Any], role: str = "owner") -> httpx.Response:
    token = await e.c.sign_in(role)
    return await e.client.patch(f"/v1/workspaces/{e.c.workspace_id}", json=body, headers=as_(token))


async def get(e: Env, path: str) -> dict[str, Any]:
    r = await call(e, "GET", path)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


class TestMonth:
    def test_fr_l3_the_month_is_the_utc_month(self) -> None:
        december = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
        assert quotas.month_start(december) == datetime(2026, 12, 1, tzinfo=UTC)
        assert quotas.next_month(december) == datetime(2027, 1, 1, tzinfo=UTC)
        assert quotas.next_month(datetime(2028, 2, 1, tzinfo=UTC)) == datetime(
            2028, 3, 1, tzinfo=UTC
        )


class TestBudget:
    async def test_fr_l3_spend_at_the_budget_refuses(self, committed: Committed) -> None:
        engine, ws = committed.engine, committed.workspace_id
        await spend(committed, "9.99")
        await quotas.check_budget(engine, ws, Decimal(10))
        await spend(committed, "0.01")
        with pytest.raises(error_cls()) as caught:
            await quotas.check_budget(engine, ws, Decimal(10))
        assert (caught.value.code, caught.value.status) == ("quota_exceeded", 429)
        assert caught.value.details == {"kind": "budget", "limit": 10.0}

    async def test_fr_l3_last_months_spend_does_not_count(self, committed: Committed) -> None:
        await spend(committed, "500", at="date_trunc('month', now(), 'UTC') - interval '1 second'")
        await quotas.check_budget(committed.engine, committed.workspace_id, Decimal(10))

    async def test_fr_l3_the_own_budget_lowers_the_cap_and_never_raises_it(
        self,
        env: Env,  # noqa: F811
    ) -> None:
        c = env.c
        await spend(c, "7")
        assert (await patch(env, {"monthly_budget_usd": 5})).status_code == 200
        with pytest.raises(error_cls()):
            await quotas.check_budget(c.engine, c.workspace_id, Decimal(50))
        assert (await patch(env, {"monthly_budget_usd": 900})).status_code == 200
        with pytest.raises(error_cls()):
            await quotas.check_budget(c.engine, c.workspace_id, Decimal(6))
        r = await patch(env, {"monthly_budget_usd": None})
        assert r.json()["monthly_budget_usd"] is None
        await quotas.check_budget(c.engine, c.workspace_id, Decimal(50))

    async def test_fr_l3_an_exhausted_budget_ends_the_post_job_dead_without_a_call(
        self,
        env: Env,  # noqa: F811
        rig: Rig,  # noqa: F811
    ) -> None:
        await ready(env)
        slot = await add_slot(env)
        await spend(env.c, "50")
        row = await go(env, rig, slot, ok=False)
        assert row["status"] == "dead"
        assert row["error"]["code"] == "quota_exceeded"
        assert "monthly budget" in row["error"]["message"]
        assert len(rig.text.calls) == 0
        body = await get(env, f"/v1/workspaces/{env.c.workspace_id}/usage")
        assert body["today"]["posts"]["used"] == 0  # nothing was written

    async def test_fr_l3_a_written_post_can_be_edited_and_approved_with_the_budget_spent(
        self,
        env: Env,  # noqa: F811
        rig: Rig,  # noqa: F811
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        await spend(env.c, "50")
        calls = len(rig.text.calls)
        r = await edit(env, post, ig(text="Ramen tonight"))
        assert r.status_code == 200, r.text
        (row,) = await run_jobs(env, rig, job_of(r))
        assert row["status"] == "succeeded", row["error"]
        assert len(rig.text.calls) == calls
        flags = (await variant(env, post))["review_flags"]
        assert [(f["level"], f["code"]) for f in flags] == [("warn", "claims_check_failed")]
        r = await call(env, "POST", f"/v1/posts/{post}/approve", {"base_version": 2})
        assert r.status_code == 200, r.text

    @pytest.mark.parametrize("budget", [0, 0.5, -1, 100001, 5.001, "many"])
    async def test_fr_l3_an_impossible_budget_is_422(
        self,
        env: Env,  # noqa: F811
        budget: Any,
    ) -> None:
        assert (await patch(env, {"monthly_budget_usd": budget})).status_code == 422

    async def test_fr_l3_an_editor_cannot_set_the_budget(
        self,
        env: Env,  # noqa: F811
    ) -> None:
        r = await patch(env, {"monthly_budget_usd": 5}, role="editor")
        assert r.status_code == 403


class TestUsage:
    async def test_fr_l3_usage_shows_each_limit_and_what_was_used(
        self,
        env: Env,  # noqa: F811
    ) -> None:
        c = env.c
        await spend(c, "1.25")
        await quotas.charge(c.engine, c.workspace_id, "posts", 50)
        body = await get(env, f"/v1/workspaces/{c.workspace_id}/usage")
        assert body["budget"]["used_usd"] == 1.25
        assert body["budget"]["limit_usd"] == body["budget"]["max_usd"] == 50
        assert body["today"]["posts"] == {"used": 1, "limit": 50}
        assert body["today"]["renders"] == {"used": 0, "limit": 20}
        assert body["today"]["requests"] == {"used": 0, "limit": 1000}
        now = datetime.now(UTC)
        assert datetime.fromisoformat(body["budget"]["resets_at"]) == quotas.next_month(now)


class TestCostPerPost:
    async def test_fr_l6_the_calls_that_write_a_post_count_towards_it(
        self,
        env: Env,  # noqa: F811
        rig: Rig,  # noqa: F811
    ) -> None:
        await ready(env)
        slot = await add_slot(env)
        row = await go(env, rig, slot)
        records = await rows(env.c.engine, "SELECT slot_id, job_id FROM usage_records")
        assert records
        assert {(r["slot_id"], r["job_id"]) for r in records} == {(slot, row["id"])}

        await sql(env.c.engine, "UPDATE usage_records SET cost_usd = 0")
        await spend(env.c, "0.04", slot_id=slot)
        await spend(env.c, "3")  # about the brand, not this post
        post = await scalar(env.c.engine, "SELECT id FROM posts WHERE slot_id = :s", s=slot)
        assert await get(env, f"/v1/posts/{post}/cost") == {
            "post_id": str(post),
            "cost_usd": 0.04,
        }

    async def test_fr_l6_a_slot_deleted_meanwhile_still_records_the_call(
        self,
        env: Env,  # noqa: F811
        rig: Rig,  # noqa: F811
    ) -> None:
        with serving(uuid.uuid4()):
            await rig.registry.images(
                importlib.import_module("app.providers.image.base").PromptSpec(
                    subject="A bowl of ramen", aspect="1:1"
                ),
                workspace_id=env.c.workspace_id,
            )
        (record,) = await rows(env.c.engine, "SELECT slot_id FROM usage_records")
        assert record["slot_id"] is None
