"""Workspace export (FR-L5, NFR-C4): the `workspace_export` job writes a ZIP of one JSON file per
table and a media manifest with a download link per file. The owner downloads it from the app for
`LIFETIME`; then the `workspace_export_cleanup` job queued with it deletes it."""

import asyncio
import json
import tempfile
import uuid
import zipfile
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import IO, Any, Literal

import structlog
from sqlalchemy import RowMapping, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.settings import get_settings
from app.db.base import Base
from app.domain.accounts import ApiKey, Invite, Membership, User, Workspace
from app.domain.analytics import MetricSnapshot
from app.domain.approvals import ApprovalLink
from app.domain.assets import Asset
from app.domain.audit import AuditEvent
from app.domain.brands import Brand, BrandProfileVersion, CrawlPage
from app.domain.calendar import CalendarSlot
from app.domain.client_links import ClientLink, PostComment
from app.domain.jobs import FINISHED, Job, JobStatus
from app.domain.learnings import Learning
from app.domain.links import LinkClick, ShortLink
from app.domain.photo_requests import PhotoRequest
from app.domain.posts import Post, PostAlternative, PostVariant
from app.domain.publishing import PublishAttempt
from app.domain.reviews import ReviewEvent
from app.domain.social_accounts import AggregatorProfile, SocialAccount
from app.domain.strategy import Strategy
from app.domain.usage import UsageRecord
from app.domain.voice import VoicePost, VoiceProfile
from app.domain.webhooks import Webhook
from app.providers.email.base import Email, EmailError, EmailProvider
from app.providers.storage.base import Storage
from app.providers.storage.keys import asset_key, workspace_export_key
from app.services import audit
from app.workers.queue import JobContext, JobQueue

log = structlog.get_logger()

TYPE = "workspace_export"
CLEANUP = "workspace_export_cleanup"
LIFETIME = timedelta(days=7)
URL_SECONDS = 900
BATCH = 500  # rows read and written at a time

EXPORTED: tuple[type[Base], ...] = (
    Membership,
    Invite,
    ApiKey,
    Webhook,
    Brand,
    BrandProfileVersion,
    VoiceProfile,
    VoicePost,
    Strategy,
    CalendarSlot,
    Post,
    PostVariant,
    PostAlternative,
    ReviewEvent,
    PostComment,
    PublishAttempt,
    Asset,
    PhotoRequest,
    SocialAccount,
    ShortLink,
    LinkClick,
    MetricSnapshot,
    Learning,
    UsageRecord,
    AuditEvent,
)
# Left out: the partner's key, links that approve posts, and working data that is purged anyway.
LEFT_OUT: tuple[type[Base], ...] = (
    AggregatorProfile,
    ApprovalLink,
    ClientLink,
    Job,
    CrawlPage,
)
# Never in the file: what proves or signs something, and our own bookkeeping.
HIDDEN = {
    "workspace_id",
    "token_hash",
    "key_hash",
    "secret",
    "pin",
    "pin_failures",
    "url_hash",
    "idempotency_key",
    "export_key",
    "whatsapp_check",
}


@dataclass(frozen=True)
class ExportView:
    status: Literal["preparing", "ready", "failed"]
    requested_at: datetime
    expires_at: datetime | None = None
    url: str | None = None


async def _latest(db: AsyncSession, workspace_id: uuid.UUID) -> Job | None:
    job: Job | None = await db.scalar(
        select(Job)
        .where(Job.workspace_id == workspace_id, Job.type == TYPE)
        .order_by(Job.id.desc())
        .limit(1)
    )
    return job


async def request(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Queues an export, or keeps the one still being prepared."""
    # The workspace row's lock makes concurrent requests queue one.
    await db.execute(
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update(key_share=True)
    )
    job = await _latest(db, workspace_id)
    if job is None or job.status in FINISHED:
        await JobQueue.enqueue(
            db,
            workspace_id=workspace_id,
            type=TYPE,
            payload={"user_id": str(user_id)},
            max_attempts=3,
        )
        audit.record(db, workspace_id, "workspace.export_requested", user_id)
    await db.commit()


async def view(db: AsyncSession, storage: Storage, workspace_id: uuid.UUID) -> ExportView | None:
    """The latest export, with a short-lived link while it can be downloaded; None without one or
    once it is gone."""
    job = await _latest(db, workspace_id)
    if job is None:
        return None
    if job.status not in FINISHED:
        return ExportView("preparing", job.created_at)
    if job.status is not JobStatus.succeeded or job.result is None:
        return ExportView("failed", job.created_at)
    expires_at = datetime.fromisoformat(job.result["expires_at"])
    if expires_at <= datetime.now(UTC):
        return None
    url = await storage.signed_url(workspace_export_key(workspace_id, job.id), URL_SECONDS)
    return ExportView("ready", job.created_at, expires_at, url)


async def run(
    engine: AsyncEngine,
    storage: Storage,
    email: EmailProvider,
    ctx: JobContext,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    """The job. Its file's name is its id, so a retry replaces what an earlier attempt stored."""
    expires_at = datetime.now(UTC) + LIFETIME
    with tempfile.TemporaryFile() as file:
        await _write(engine, storage, ctx, file)
        file.seek(0)
        # shortcut: the ZIP is read whole, because Storage.put takes bytes; it holds no media.
        data = await asyncio.to_thread(file.read)
    await ctx.raise_if_cancelled()
    await storage.put(workspace_export_key(ctx.workspace_id, ctx.job_id), data)
    async with AsyncSession(engine) as db:
        await JobQueue.enqueue(
            db,
            workspace_id=ctx.workspace_id,
            type=CLEANUP,
            payload={"export_id": str(ctx.job_id)},
            run_after=expires_at,
            dedupe_key=f"{CLEANUP}:{ctx.job_id}",
        )
        to = await db.scalar(
            select(User.email)
            .join(Membership, Membership.user_id == User.id)
            .where(User.id == user_id, Membership.workspace_id == ctx.workspace_id)
        )
        await db.commit()
    if to is not None:
        url = f"{get_settings().public_web_url}/settings/data"
        text = (
            f"The copy of your workspace is ready. Sign in to download it: {url}\n\n"
            f"You can download it until {expires_at.day} {expires_at:%b}.\n"
        )
        try:
            await email.send(Email(to=to, subject="Your AutoMarketer export is ready", text=text))
        except EmailError:  # the page offers the file all the same
            log.warning("workspace_export_email_failed", workspace_id=str(ctx.workspace_id))
    return {"outcome": "stored", "expires_at": expires_at.isoformat(), "size_bytes": len(data)}


async def cleanup(storage: Storage, workspace_id: uuid.UUID, export_id: uuid.UUID) -> None:
    await storage.delete(workspace_export_key(workspace_id, export_id))


async def _write(engine: AsyncEngine, storage: Storage, ctx: JobContext, file: IO[bytes]) -> None:
    # Every file shows the same moment.
    async with engine.execution_options(isolation_level="REPEATABLE READ").connect() as conn:
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
            people = {
                str(row.id): row.email
                for row in await conn.execute(
                    select(User.id, User.email)
                    .join(Membership, Membership.user_id == User.id)
                    .where(Membership.workspace_id == ctx.workspace_id)
                )
            }
            workspace = Workspace.__table__
            found = await conn.execute(select(workspace).where(workspace.c.id == ctx.workspace_id))
            await _file(archive, "workspace.json", _batches([[_row(m) for m in found.mappings()]]))
            await _file(
                archive,
                "people.json",
                _batches([[{"id": i, "email": e} for i, e in people.items()]]),
            )
            for n, model in enumerate(EXPORTED):
                await ctx.raise_if_cancelled()
                table = model.__table__
                rows = await conn.stream(
                    select(table)
                    .where(table.c.workspace_id == ctx.workspace_id)
                    .order_by(table.c.id)
                    .execution_options(yield_per=BATCH)
                )
                await _file(
                    archive, f"{model.__tablename__}.json", _mapped(rows.mappings().partitions())
                )
                await ctx.set_progress(round(90 * (n + 1) / len(EXPORTED)))
            assets = await conn.stream(
                select(Asset.__table__)
                .where(Asset.workspace_id == ctx.workspace_id, Asset.deleted_at.is_(None))
                .order_by(Asset.id)
                .execution_options(yield_per=BATCH)
            )
            await _file(archive, "media.json", _media(storage, assets.mappings().partitions()))


def _row(row: RowMapping) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in HIDDEN}


async def _batches(batches: Sequence[list[dict[str, Any]]]) -> AsyncIterator[list[dict[str, Any]]]:
    for batch in batches:
        yield batch


async def _mapped(
    parts: AsyncIterator[Sequence[RowMapping]],
) -> AsyncIterator[list[dict[str, Any]]]:
    async for part in parts:
        yield [_row(row) for row in part]


async def _media(
    storage: Storage, parts: AsyncIterator[Sequence[RowMapping]]
) -> AsyncIterator[list[dict[str, Any]]]:
    seconds = int(LIFETIME.total_seconds())
    async for part in parts:
        yield [
            {
                "asset_id": a["id"],
                "name": a["name"],
                "type": a["type"],
                "size_bytes": a["size_bytes"],
                "url": await storage.signed_url(
                    asset_key(a["workspace_id"], a["brand_id"], a["id"], a["ext"]), seconds
                ),
            }
            for a in part
        ]


async def _file(
    archive: zipfile.ZipFile, name: str, batches: AsyncIterator[list[dict[str, Any]]]
) -> None:
    """One JSON array, a row per line, written batch by batch."""
    with archive.open(name, "w") as out:
        first = True
        async for batch in batches:
            lines = [json.dumps(r, default=str, ensure_ascii=False) for r in batch]
            if not lines:
                continue
            chunk = ("[\n" if first else ",\n") + ",\n".join(lines)
            await asyncio.to_thread(out.write, chunk.encode())
            first = False
        out.write(b"[]\n" if first else b"\n]\n")
