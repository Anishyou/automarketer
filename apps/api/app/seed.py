"""Demo seed (NFR-D2): `python -m app.seed` (`make seed`) builds a Nori Kitchen workspace on the
fake providers: user, workspace, brand, profile, saved strategy, a calendar and posts to review.
Each step is skipped when its result exists, so a re-run carries on from a failed step. The demo
login is public (it is in the repo), so this runs only on local or throwaway stacks."""

import asyncio
import functools
import secrets
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.core.errors import AppError
from app.core.security import hash_password
from app.core.settings import ConfigError, Settings, get_settings
from app.domain.accounts import Membership, Role, User, Workspace, normalize_email
from app.domain.brands import Brand
from app.domain.calendar import CalendarSlot
from app.domain.jobs import Job, JobStatus
from app.domain.posts import Post, PostVariant
from app.domain.strategy import StrategyFields, StrategyIn
from app.providers.registry import _release_slots, build_registry
from app.providers.storage import build_storage
from app.services import brand_profile
from app.services.strategy import calendar, strategies
from app.workers.handlers import (
    calendar_generation,
    manual_profile,
    post_generation,
    strategy_pillars,
)
from app.workers.queue import JobContext, JobQueue
from app.workers.runner import error_of

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "automarketer-demo"  # noqa: S105  public on purpose: see the RUNBOOK
DEMO_WORKSPACE = "Demo workspace"
DEMO_BRAND = "Nori Kitchen"
DEMO_VERTICAL = "restaurant"
DEMO_DESCRIPTION = "A small Japanese kitchen serving hand rolls and seasonal small plates."
DEMO_WEEKS = 4
DEMO_POSTS = 3

LEASE_SECONDS = 600

Run = Callable[[JobContext, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class Seeded:
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    brand_id: uuid.UUID


async def seed(
    engine: AsyncEngine,
    settings: Settings,
    *,
    email: str = DEMO_EMAIL,
    password: str = DEMO_PASSWORD,
) -> Seeded:
    if settings.providers != "fake":
        raise SystemExit("Refusing to seed: the demo seed runs only with PROVIDERS=fake.")
    email = normalize_email(email)
    async with engine.connect() as lock:
        await lock.execution_options(isolation_level="AUTOCOMMIT")
        # Concurrent seeds of one email run one after the other.
        await lock.execute(
            text("SELECT pg_advisory_lock(hashtextextended(:key, 0))"), {"key": "seed:" + email}
        )
        try:
            return await _seed(engine, settings, email, password)
        finally:
            await _release_slots(lock)


async def _seed(engine: AsyncEngine, settings: Settings, email: str, password: str) -> Seeded:
    seed_id = f"seed:{secrets.token_hex(3)}"
    async with AsyncSession(engine, expire_on_commit=False) as db:
        user = await db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, password_hash=hash_password(password))
            db.add(user)
            await db.commit()
        workspace_id = await db.scalar(
            select(Workspace.id)
            .join(Membership, Membership.workspace_id == Workspace.id)
            .where(
                Membership.user_id == user.id,
                Membership.role == Role.owner,
                Workspace.name == DEMO_WORKSPACE,
            )
            .order_by(Workspace.created_at, Workspace.id)
            .limit(1)
        )
        if workspace_id is None:
            workspace = Workspace(name=DEMO_WORKSPACE)
            db.add(workspace)
            await db.flush()
            db.add(Membership(workspace_id=workspace.id, user_id=user.id, role=Role.owner))
            await db.commit()
            workspace_id = workspace.id
        brand = await db.scalar(
            select(Brand)
            .where(Brand.workspace_id == workspace_id)
            .order_by(Brand.created_at, Brand.id)
            .limit(1)
        )
        if brand is None:
            brand = Brand(workspace_id=workspace_id, website_url=None)
            db.add(brand)
            await db.commit()
            await db.refresh(brand)  # timezone is a server default
        has_profile = await brand_profile._current(db, workspace_id, brand.id) is not None
    brand_id = brand.id

    def job(type_: str, payload: dict[str, Any], run: Run) -> Awaitable[None]:
        return _job(engine, seed_id, workspace_id, type_, payload, run)

    def registry() -> Any:
        return build_registry(settings, engine)

    if not has_profile:
        payload = {
            "brand_id": str(brand_id),
            "name": DEMO_BRAND,
            "description": DEMO_DESCRIPTION,
            "vertical": DEMO_VERTICAL,
        }
        await job(
            "manual_profile", payload, functools.partial(manual_profile.run, registry=registry())
        )

    async with AsyncSession(engine) as db:
        strategy = await strategies.get(db, workspace_id, brand_id)
    if strategy.saved_at is None:
        if len(strategy.pillars) < 4:
            await job(
                "strategy_pillars",
                {"brand_id": str(brand_id)},
                functools.partial(strategy_pillars.run, registry=registry()),
            )
        async with AsyncSession(engine, expire_on_commit=False) as db:
            strategy = await strategies.get(db, workspace_id, brand_id)
            fields = strategy.model_dump(include=set(StrategyFields.model_fields))
            await strategies.save(db, workspace_id, brand_id, StrategyIn(**fields, autopilot=False))

    async with AsyncSession(engine) as db:
        slots = await db.scalar(
            select(func.count()).select_from(CalendarSlot).where(CalendarSlot.brand_id == brand_id)
        )
    if not slots:
        tomorrow = calendar.now().astimezone(calendar.zone(brand.timezone)).date() + timedelta(1)
        await job(
            "calendar_generation",
            {"brand_id": str(brand_id), "starts_on": tomorrow.isoformat(), "weeks": DEMO_WEEKS},
            functools.partial(calendar_generation.run, registry=registry()),
        )

    async with AsyncSession(engine) as db:
        first = (
            await db.scalars(
                select(CalendarSlot.id)
                .where(CalendarSlot.brand_id == brand_id)
                .order_by(CalendarSlot.starts_at, CalendarSlot.id)
                .limit(DEMO_POSTS)
            )
        ).all()
        with_post = set(
            (await db.scalars(select(Post.slot_id).where(Post.slot_id.in_(first)))).all()
        )
    generated = [slot_id for slot_id in first if slot_id not in with_post]
    for slot_id in generated:
        run = functools.partial(
            post_generation.run, registry=registry(), storage=build_storage(settings)
        )
        await job("post_generation", {"slot_id": str(slot_id)}, run)

    # Only the posts this run made: a seeded post edited since (recheck_pending) is the user's.
    async with AsyncSession(engine) as db:
        variants = await db.execute(
            select(Post.id, PostVariant.asset_id, PostVariant.review_flags)
            .join(PostVariant, PostVariant.post_id == Post.id)
            .where(Post.slot_id.in_(generated))
            .order_by(Post.id)
        )
        for post_id, asset_id, flags in variants:
            codes = {f["code"] for f in flags if f["level"] == "block"}
            if asset_id is None or codes:
                listed = ", ".join(sorted(codes or {"no_visual"}))
                raise SystemExit(f"Seed failed: post {post_id} is blocked ({listed}).")
    return Seeded(user.id, workspace_id, brand_id)


async def _job(
    engine: AsyncEngine,
    seed_id: str,
    workspace_id: uuid.UUID,
    type_: str,
    payload: dict[str, Any],
    run: Run,
) -> None:
    """Runs one handler in-process on a job the seed holds, so no worker can claim it."""
    async with AsyncSession(engine) as db:
        job_id = (
            await JobQueue.enqueue(
                db, workspace_id=workspace_id, type=type_, payload=payload, max_attempts=1
            )
        ).id
        await db.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(
                status=JobStatus.running,
                attempts=1,
                locked_by=seed_id,
                locked_until=func.now() + timedelta(seconds=LEASE_SECONDS),
            )
        )
        await db.commit()
    queue = JobQueue(engine, seed_id, LEASE_SECONDS)
    try:
        result = await run(JobContext(job_id, workspace_id, 1, queue), payload)
    except Exception as exc:
        await queue.finish(job_id, JobStatus.dead, error=error_of(exc))
        raise
    except BaseException:
        # Interrupted (Ctrl-C, cancel): end the job, or the app would hand it back as pending.
        await asyncio.shield(queue.finish(job_id, JobStatus.cancelled))
        raise
    await queue.finish(job_id, JobStatus.succeeded, result=result)


async def _main(settings: Settings) -> None:
    engine = create_async_engine(settings.database_url, hide_parameters=True)
    try:
        seeded = await seed(engine, settings)
    finally:
        await engine.dispose()
    print(f"Sign in at {settings.public_web_url}/auth")
    print(f"Email:     {DEMO_EMAIL}")
    print(f"Password:  {DEMO_PASSWORD}")
    print(f"Workspace: {seeded.workspace_id}")


def main() -> None:
    try:
        asyncio.run(_main(get_settings()))
    except (ConfigError, AppError) as exc:
        raise SystemExit(f"Seed failed: {exc}") from None


if __name__ == "__main__":
    main()
