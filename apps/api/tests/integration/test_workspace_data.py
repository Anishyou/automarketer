"""Export and deletion of a workspace (FR-L5, NFR-C4)."""

import asyncio
import io
import json
import re
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app import worker
from app.core.errors import AppError
from app.core.security import hash_token, secret_box
from app.core.settings import get_settings
from app.db.base import Base
from app.domain.accounts import ApiKey, Membership, Role, User
from app.domain.assets import Asset
from app.domain.jobs import Job, JobStatus
from app.domain.posts import PostVariant
from app.domain.publishing import PublishAttempt
from app.domain.social_accounts import AggregatorProfile, profile_key_aad
from app.providers.aggregator import AggregatorClient, build_aggregator
from app.providers.email.base import Email, EmailError
from app.providers.email.fake import FakeEmailProvider
from app.providers.storage.base import ObjectNotFound
from app.providers.storage.keys import asset_key, export_key, workspace_export_key
from app.providers.storage.local import LocalDiskStorage
from app.services import workspace_deletion, workspace_export
from app.workers.handlers import workspace_export as handler
from tests.conftest import Committed
from tests.helpers import SignIn, add_job, as_, job_row, make_worker, seed_post, sql
from tests.integration.test_publish_notices import isolate  # noqa: F401  (a fixture)
from tests.integration.test_publishing import Rig as Publishing
from tests.integration.test_tenant_isolation import TABLES, Tenant, rows, seed

GRACE = timedelta(days=7)


@pytest.fixture
def storage(tmp_path: Path) -> LocalDiskStorage:
    return LocalDiskStorage(tmp_path, signing_key=b"k" * 32)


@pytest.fixture
def aggregator() -> AggregatorClient:
    return build_aggregator(get_settings())


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


async def missing(storage: LocalDiskStorage, key: str) -> bool:
    try:
        await storage.get(key)
    except ObjectNotFound:
        return True
    return False


class Stored:
    """A tenant with every table filled, its files stored and its partner profile readable."""

    def __init__(self, engine: AsyncEngine, storage: LocalDiskStorage, tenant: Tenant) -> None:
        self.engine, self.storage, self.tenant = engine, storage, tenant
        self.workspace_id = tenant.ids["workspace_id"]
        self.keys: list[str] = []

    async def fill(self) -> None:
        ws, brand = self.workspace_id, self.tenant.ids["brand_id"]
        async with AsyncSession(self.engine) as db, db.begin():
            original = await db.get(Asset, self.tenant.ids["asset_id"])
            assert original is not None
            child = Asset(
                workspace_id=ws,
                brand_id=brand,
                parent_id=original.id,
                variant="4:5",
                type="image",
                source="uploaded",
                name="child",
                ext="png",
                size_bytes=1,
                deleted_at=datetime.now(UTC),
            )
            db.add(child)
            await db.flush()
            attempt = (
                await db.scalars(select(PublishAttempt).where(PublishAttempt.workspace_id == ws))
            ).one()
            attempt.export_key = export_key(ws, brand, attempt.post_variant_id)
            export = Job(workspace_id=ws, type="workspace_export", status="succeeded")
            db.add(export)
            await db.flush()
            profile = (
                await db.scalars(
                    select(AggregatorProfile).where(AggregatorProfile.workspace_id == ws)
                )
            ).one()
            profile.profile_key = secret_box(get_settings()).encrypt(
                f"fake-profile-{ws.hex}", profile_key_aad(brand)
            )
            self.keys = [
                asset_key(ws, brand, original.id, "png"),
                asset_key(ws, brand, child.id, "png"),
                attempt.export_key,
                workspace_export_key(ws, export.id),
            ]
        for key in self.keys:
            await self.storage.put(key, b"bytes")

    async def due(self, ago: timedelta = timedelta(minutes=1)) -> None:
        await sql(
            self.engine,
            "UPDATE workspaces SET delete_after = now() - CAST(:ago AS interval) WHERE id = :i",
            ago=ago,
            i=self.workspace_id,
        )

    async def snapshot(self) -> dict[str, list[Any]]:
        async with AsyncSession(self.engine) as db:
            return await rows(db, self.tenant)


@pytest.fixture
async def pair(scratch_engine: AsyncEngine, storage: LocalDiskStorage) -> tuple[Stored, Stored]:
    async with AsyncSession(scratch_engine, expire_on_commit=False) as db:
        tenants = [await seed(db, name) for name in ("Alpha", "Bravo")]
        await db.commit()
    a, b = (Stored(scratch_engine, storage, t) for t in tenants)
    await a.fill()
    await b.fill()
    return a, b


class TestDeletionRoutes:
    async def _plan(self, client: AsyncClient, ws: Any, token: str, name: str) -> Response:
        return await client.post(
            f"/v1/workspaces/{ws.id}/deletion", json={"name": name}, headers=as_(token)
        )

    async def test_fr_l5_the_owner_plans_and_cancels(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn, db_session: AsyncSession
    ) -> None:
        owner = await sign_in("owner")
        r = await self._plan(auth_client, workspace, owner, "nori kitchen")
        assert code(r) == (422, "name_mismatch")
        r = await self._plan(auth_client, workspace, owner, " Nori Kitchen ")
        assert r.status_code == 200
        due = r.json()["delete_after"]
        left = datetime.fromisoformat(due) - datetime.now(UTC)
        assert GRACE - timedelta(minutes=1) < left <= GRACE
        again = await self._plan(auth_client, workspace, owner, "Nori Kitchen")
        assert again.json()["delete_after"] == due  # asking again does not move it
        me = (await auth_client.get("/v1/me", headers=as_(owner))).json()
        assert me["memberships"][0]["delete_after"] == due

        url = f"/v1/workspaces/{workspace.id}"
        assert (await auth_client.get(url, headers=as_(owner))).status_code == 200
        r = await auth_client.patch(url, json={"name": "New"}, headers=as_(owner))
        assert code(r) == (409, "workspace_deleting")

        assert (await auth_client.delete(f"{url}/deletion", headers=as_(owner))).status_code == 204
        r = await auth_client.patch(url, json={"name": "New"}, headers=as_(owner))
        assert r.status_code == 200
        actions = await db_session.scalars(
            text("SELECT action FROM audit_events WHERE workspace_id = :i ORDER BY id"),
            {"i": workspace.id},
        )
        assert list(actions) == ["workspace.deletion_planned", "workspace.deletion_cancelled"]

    async def test_fr_l5_everyone_else_loses_access_at_once(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn, db_session: AsyncSession
    ) -> None:
        owner, admin = await sign_in("owner"), await sign_in("admin")
        owner_id = await db_session.scalar(
            select(Membership.user_id).where(Membership.role == Role.owner)
        )
        assert owner_id is not None
        db_session.add(
            ApiKey(
                workspace_id=workspace.id,
                name="Zapier",
                prefix="am_live_0000",
                key_hash=hash_token("am_live_test"),
                role=Role.admin,
                created_by=owner_id,
            )
        )
        await db_session.flush()
        url = f"/v1/workspaces/{workspace.id}"
        key = {"Authorization": "Bearer am_live_test"}
        assert (await auth_client.get(url, headers=key)).status_code == 200
        assert (await self._plan(auth_client, workspace, owner, "Nori Kitchen")).status_code == 200
        assert code(await auth_client.get(url, headers=as_(admin))) == (404, "workspace_not_found")
        assert (await auth_client.get("/v1/me", headers=as_(admin))).json()["memberships"] == []
        auth_client.cookies.clear()
        assert code(await auth_client.get(url, headers=key)) == (404, "workspace_not_found")

    async def test_fr_l5_after_the_grace_the_owner_cannot_cancel(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn, db_session: AsyncSession
    ) -> None:
        owner = await sign_in("owner")
        workspace.delete_after = datetime.now(UTC) - timedelta(seconds=1)
        await db_session.flush()
        r = await auth_client.delete(f"/v1/workspaces/{workspace.id}/deletion", headers=as_(owner))
        assert code(r) == (404, "workspace_not_found")

    @pytest.mark.parametrize("role", ["admin", "editor", "viewer"])
    async def test_fr_l5_only_the_owner(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn, role: str
    ) -> None:
        token = await sign_in(role)
        r = await self._plan(auth_client, workspace, token, "Nori Kitchen")
        assert code(r) == (403, "forbidden")
        url = f"/v1/workspaces/{workspace.id}/export"
        for method in ("GET", "POST"):
            assert code(await auth_client.request(method, url, headers=as_(token))) == (
                403,
                "forbidden",
            )


@pytest.mark.usefixtures("isolate")
class TestPause:
    async def test_fr_l5_nothing_runs_until_it_is_cancelled(
        self, committed: Committed, storage: LocalDiskStorage
    ) -> None:
        c = committed
        rig = Publishing(c, storage)
        due = await seed_post(
            c.engine, c.workspace_id, starts_in=timedelta(minutes=-1), storage=storage
        )
        later = await seed_post(c.engine, c.workspace_id, storage=storage)
        job = await add_job(c.engine, c.workspace_id)
        await sql(
            c.engine,
            "UPDATE workspaces SET delete_after = now() + interval '7 days' WHERE id = :i",
            i=c.workspace_id,
        )
        assert set((await rig.tick()).values()) == {0}
        assert not await make_worker(c.engine).run_once()
        assert (await job_row(c.engine, job))["status"] == "queued"

        async with AsyncSession(c.engine) as db:
            await workspace_deletion.cancel(db, c.workspace_id, await owner_of(c))
        assert await make_worker(c.engine).run_once()
        assert (await job_row(c.engine, job))["status"] == "succeeded"
        assert await status_of(c, due.post_id) == ("failed", workspace_deletion.MISSED)
        assert (await rig.tick())["scheduled"] == 1
        assert await status_of(c, later.post_id) == ("scheduled", None)

    @pytest.mark.parametrize("live", [False, True])
    async def test_fr_l5_a_post_handed_to_its_job_does_not_go_out_days_late(
        self, committed: Committed, storage: LocalDiskStorage, live: bool
    ) -> None:
        c = committed
        rig = Publishing(c, storage)
        post = await seed_post(
            c.engine, c.workspace_id, starts_in=timedelta(minutes=-1), storage=storage
        )
        await rig.tick()
        assert await status_of(c, post.post_id) == ("publishing", None)
        if live:  # one channel is out already, so the others follow
            async with AsyncSession(c.engine) as db, db.begin():
                variant = await db.scalar(
                    select(PostVariant).where(PostVariant.post_id == post.post_id)
                )
                assert variant is not None
                db.add(
                    PublishAttempt(
                        workspace_id=c.workspace_id,
                        post_id=post.post_id,
                        post_variant_id=variant.id,
                        platform=variant.platform,
                        attempt_no=1,
                        round=1,
                        idempotency_key=f"{variant.id}:1",
                        status="unknown",
                    )
                )
        await sql(
            c.engine,
            "UPDATE workspaces SET delete_after = now() + interval '1 day' WHERE id = :i",
            i=c.workspace_id,
        )
        async with AsyncSession(c.engine) as db:
            await workspace_deletion.cancel(db, c.workspace_id, await owner_of(c))
        want = ("publishing", None) if live else ("failed", workspace_deletion.MISSED)
        assert await status_of(c, post.post_id) == want

    async def test_fr_l5_an_export_still_runs(self, committed: Committed) -> None:
        c = committed
        await sql(
            c.engine,
            "UPDATE workspaces SET delete_after = now() + interval '7 days' WHERE id = :i",
            i=c.workspace_id,
        )
        job = await add_job(c.engine, c.workspace_id, "workspace_export")
        ran: list[uuid.UUID] = []

        async def run(ctx: Any, payload: Any) -> None:
            ran.append(ctx.job_id)

        assert await make_worker(c.engine, handlers={"workspace_export": run}).run_once()
        assert ran == [job]
        # Once the deletion is due nobody could download it, and its file would be left behind.
        await add_job(c.engine, c.workspace_id, "workspace_export")
        await sql(
            c.engine, "UPDATE workspaces SET delete_after = now() WHERE id = :i", i=c.workspace_id
        )
        assert not await make_worker(c.engine, handlers={"workspace_export": run}).run_once()


async def owner_of(c: Committed) -> uuid.UUID:
    await c.sign_in("owner")
    async with AsyncSession(c.engine) as db:
        found = await db.scalar(
            select(Membership.user_id).where(Membership.workspace_id == c.workspace_id)
        )
        assert found is not None
        return found


async def status_of(c: Committed, post_id: uuid.UUID) -> tuple[str, str | None]:
    async with c.engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT status, failure_reason FROM posts WHERE id = :i"), {"i": post_id}
            )
        ).one()
        return row.status, row.failure_reason


class TestDelete:
    async def test_nfr_c4_every_row_file_and_profile_goes_and_nobody_elses(
        self,
        pair: tuple[Stored, Stored],
        storage: LocalDiskStorage,
        aggregator: AggregatorClient,
    ) -> None:
        a, b = pair
        box = secret_box(get_settings())
        before = await b.snapshot()
        assert all((await a.snapshot()).values())  # every table has a row to delete
        await sql(
            a.engine,
            "UPDATE workspaces SET delete_after = now() + interval '1 hour' WHERE id = :i",
            i=a.workspace_id,
        )
        assert await workspace_deletion.run_due(a.engine, storage, aggregator, box) == 0
        await a.due()
        assert await workspace_deletion.run_due(a.engine, storage, aggregator, box) == 1
        assert not any((await a.snapshot()).values())
        assert [await missing(storage, k) for k in a.keys] == [True] * 4
        assert aggregator.fake is not None
        assert aggregator.fake.deleted_profiles == [f"fake-profile-{a.workspace_id.hex}"]
        assert await b.snapshot() == before
        assert [await missing(storage, k) for k in b.keys] == [False] * 4
        async with AsyncSession(a.engine) as db:
            assert list(await db.scalars(select(User.email))) == ["bravo@example.com"]

    async def test_nfr_c4_a_member_of_another_workspace_keeps_their_account(
        self,
        pair: tuple[Stored, Stored],
        storage: LocalDiskStorage,
        aggregator: AggregatorClient,
    ) -> None:
        a, b = pair
        await sql(
            a.engine,
            "INSERT INTO memberships (id, workspace_id, user_id, role) "
            "SELECT gen_random_uuid(), :b, user_id, 'viewer' FROM memberships "
            "WHERE workspace_id = :a",
            a=a.workspace_id,
            b=b.workspace_id,
        )
        await a.due()
        await workspace_deletion.run_due(a.engine, storage, aggregator, secret_box(get_settings()))
        async with AsyncSession(a.engine) as db:
            assert await db.scalar(select(func.count()).select_from(User)) == 2

    async def test_fr_l5_a_storage_error_leaves_the_rest_for_the_next_tick(
        self,
        pair: tuple[Stored, Stored],
        storage: LocalDiskStorage,
        aggregator: AggregatorClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        a, _ = pair
        box = secret_box(get_settings())
        await a.due()
        with monkeypatch.context() as m:

            async def broken(self: Any, key: str) -> None:
                raise OSError("disk")

            m.setattr(LocalDiskStorage, "delete", broken)
            assert await workspace_deletion.run_due(a.engine, storage, aggregator, box) == 0
        assert (await a.snapshot())["assets"]  # still named, so still found next time
        assert await workspace_deletion.run_due(a.engine, storage, aggregator, box) == 1

    async def test_fr_l5_a_cancel_that_waited_past_the_end_is_refused(
        self,
        pair: tuple[Stored, Stored],
        storage: LocalDiskStorage,
        aggregator: AggregatorClient,
    ) -> None:
        a, _ = pair
        user_id = await owner_of(Committed(a.engine, a.workspace_id))
        await sql(
            a.engine,
            "UPDATE workspaces SET delete_after = now() + interval '300 ms' WHERE id = :i",
            i=a.workspace_id,
        )
        async with AsyncSession(a.engine) as db:
            await db.execute(select(func.now()))  # the request's transaction starts in time
            await asyncio.sleep(0.4)
            with pytest.raises(AppError, match="Workspace not found"):
                await workspace_deletion.cancel(db, a.workspace_id, user_id)
        box = secret_box(get_settings())
        assert await workspace_deletion.run_due(a.engine, storage, aggregator, box) == 1

    async def test_fr_l5_a_short_link_click_never_waits_for_a_deletion(
        self,
        pair: tuple[Stored, Stored],
        storage: LocalDiskStorage,
        aggregator: AggregatorClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        a, _ = pair
        await a.due()
        clicked = 0

        async def slow(self: Any, key: str) -> None:
            nonlocal clicked
            if clicked == 0:
                await sql(
                    a.engine,
                    "INSERT INTO link_clicks SELECT (jsonb_populate_record(c, "
                    "jsonb_build_object('id', gen_random_uuid()))).* FROM link_clicks c "
                    "WHERE workspace_id = :i LIMIT 1",
                    i=a.workspace_id,
                )
            clicked += 1

        monkeypatch.setattr(LocalDiskStorage, "delete", slow)
        box = secret_box(get_settings())
        async with asyncio.timeout(20):
            assert await workspace_deletion.run_due(a.engine, storage, aggregator, box) == 1
        assert clicked

    async def test_fr_l5_a_running_job_is_waited_for(
        self,
        pair: tuple[Stored, Stored],
        storage: LocalDiskStorage,
        aggregator: AggregatorClient,
    ) -> None:
        a, _ = pair
        await sql(
            a.engine,
            "UPDATE jobs SET status = 'running', locked_until = now() + interval '1 minute' "
            "WHERE workspace_id = :i AND type = 'noop'",
            i=a.workspace_id,
        )
        await a.due()
        box = secret_box(get_settings())
        assert await workspace_deletion.run_due(a.engine, storage, aggregator, box) == 0
        assert not await missing(storage, a.keys[0])

    @pytest.mark.parametrize(
        ("status", "ago", "deleted"),
        [
            (500, timedelta(minutes=1), 0),  # tried again at the next tick
            (500, timedelta(days=1, minutes=1), 1),  # not for ever
            (400, timedelta(minutes=1), 1),  # the partner will never delete it
        ],
    )
    async def test_fr_l5_a_partner_that_fails_holds_it_up_for_a_day_at_most(
        self,
        pair: tuple[Stored, Stored],
        storage: LocalDiskStorage,
        aggregator: AggregatorClient,
        status: int,
        ago: timedelta,
        deleted: int,
    ) -> None:
        a, _ = pair
        await a.due(ago)
        assert aggregator.fake is not None
        aggregator.fake.fail_next = [Response(status, json={"status": "error"})]
        box = secret_box(get_settings())
        assert await workspace_deletion.run_due(a.engine, storage, aggregator, box) == deleted

    async def test_fr_l5_the_worker_tick_deletes_what_is_due(
        self,
        pair: tuple[Stored, Stored],
        storage: LocalDiskStorage,
        aggregator: AggregatorClient,
    ) -> None:
        a, _ = pair
        await a.due()
        out = await worker.tick(
            a.engine,
            publishers={},
            storage=storage,
            aggregator=aggregator,
            box=secret_box(get_settings()),
        )
        assert out["workspaces_deleted"] == 1


class TestExport:
    def test_nfr_c4_every_table_is_exported_or_left_out_on_purpose(self) -> None:
        named = {m.__tablename__ for m in (*workspace_export.EXPORTED, *workspace_export.LEFT_OUT)}
        assert named == {t.name for t in TABLES}

    def test_nfr_s6_no_column_that_proves_something_is_exported(self) -> None:
        exported = {
            c
            for m in workspace_export.EXPORTED
            for c in Base.metadata.tables[m.__tablename__].c.keys()  # noqa: SIM118
            if c not in workspace_export.HIDDEN
        }
        suspicious = re.compile("hash(?!tags)|secret|token|key|pin$|password")
        assert {c for c in exported if suspicious.search(c)} == {
            "api_key_id",
            "input_tokens",
            "output_tokens",
        }

    async def _run(self, a: Stored, email: FakeEmailProvider) -> tuple[uuid.UUID, dict[str, Any]]:
        async with AsyncSession(a.engine) as db:
            user_id = await db.scalar(
                select(Membership.user_id).where(Membership.workspace_id == a.workspace_id)
            )
            assert user_id is not None
            await sql(a.engine, "DELETE FROM jobs WHERE type = 'workspace_export'")
            await workspace_export.request(db, a.workspace_id, user_id)
            await workspace_export.request(db, a.workspace_id, user_id)  # keeps the one waiting
            jobs = list(await db.scalars(select(Job).where(Job.type == "workspace_export")))
        assert len(jobs) == 1
        await sql(a.engine, "UPDATE jobs SET status = 'succeeded' WHERE type = 'noop'")
        handlers = {
            "workspace_export": partial(handler.run, storage=a.storage, email=email),
            "workspace_export_cleanup": partial(handler.cleanup, storage=a.storage),
        }
        await make_worker(a.engine, handlers=handlers).run_once()
        return jobs[0].id, await job_row(a.engine, jobs[0].id)

    async def test_nfr_c4_the_file_holds_the_workspaces_rows_and_no_secret(
        self, pair: tuple[Stored, Stored], storage: LocalDiskStorage
    ) -> None:
        a, _ = pair
        email = FakeEmailProvider()
        job_id, job = await self._run(a, email)
        assert job["status"] == "succeeded", job["error"]
        data = await storage.get(workspace_export_key(a.workspace_id, job_id))
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = {n: json.loads(archive.read(n)) for n in archive.namelist()}
        tables = {f"{m.__tablename__}.json" for m in workspace_export.EXPORTED}
        assert set(files) == tables | {"workspace.json", "people.json", "media.json"}
        assert all(files.values())
        assert files["workspace.json"][0]["name"] == "Alpha"
        assert files["people.json"][0]["email"] == "alpha@example.com"
        everything = json.dumps(files)
        assert "Bravo" not in everything and "bravo" not in everything
        assert hash_token("key-Alpha") not in everything
        media = {m["asset_id"]: m for m in files["media.json"]}
        assert len(media) == 2  # a photo and a video, not the deleted photo
        photo = media[str(a.tenant.ids["asset_id"])]
        assert photo["url"].startswith("http")

        (sent,) = email.sent
        assert sent.to == "alpha@example.com"
        assert "/settings/data" in sent.text and str(a.workspace_id) not in sent.text

        async with AsyncSession(a.engine) as db:
            found = await workspace_export.view(db, storage, a.workspace_id)
        assert found is not None and found.status == "ready" and found.url

    async def test_fr_l5_a_failed_email_does_not_lose_the_file(
        self, pair: tuple[Stored, Stored]
    ) -> None:
        class Down(FakeEmailProvider):
            async def send(self, email: Email) -> None:
                raise EmailError("down")

        _, job = await self._run(pair[0], Down())
        assert (job["status"], job["result"]["outcome"]) == ("succeeded", "stored")

    async def test_fr_l5_the_file_is_deleted_after_a_week(
        self, pair: tuple[Stored, Stored], storage: LocalDiskStorage
    ) -> None:
        a, _ = pair
        email = FakeEmailProvider()
        job_id, _ = await self._run(a, email)
        week = timedelta(days=7)
        async with AsyncSession(a.engine) as db:
            cleanup = (
                await db.scalars(select(Job).where(Job.type == "workspace_export_cleanup"))
            ).one()
        assert abs(cleanup.run_after - datetime.now(UTC) - week) < timedelta(minutes=1)
        await sql(a.engine, "UPDATE jobs SET run_after = now() WHERE status = 'queued'")
        handlers = {"workspace_export_cleanup": partial(handler.cleanup, storage=storage)}
        assert await make_worker(a.engine, handlers=handlers).run_once()
        assert await missing(storage, workspace_export_key(a.workspace_id, job_id))

    async def test_fr_l5_the_routes_follow_the_job(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn, db_session: AsyncSession
    ) -> None:
        headers = as_(await sign_in("owner"))
        url = f"/v1/workspaces/{workspace.id}/export"
        assert (await auth_client.get(url, headers=headers)).json() == {"export": None}
        r = await auth_client.post(url, headers=headers)
        assert r.status_code == 202
        assert r.json()["export"]["status"] == "preparing"
        job = (await db_session.scalars(select(Job).where(Job.workspace_id == workspace.id))).one()
        for status, days, expected in (
            (JobStatus.dead, 7, "failed"),
            (JobStatus.succeeded, 7, "ready"),
            (JobStatus.succeeded, -1, None),
        ):
            job.status = status
            job.result = {"expires_at": (datetime.now(UTC) + timedelta(days=days)).isoformat()}
            await db_session.flush()
            found = (await auth_client.get(url, headers=headers)).json()["export"]
            assert (found and found["status"]) == expected
            assert bool(found and found["url"]) == (expected == "ready")
