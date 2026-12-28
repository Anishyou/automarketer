from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Enum, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped


class JobStatus(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    dead = "dead"  # the dead-letter state: attempts ran out or the job can never run
    cancelled = "cancelled"


FINISHED = frozenset({JobStatus.succeeded, JobStatus.dead, JobStatus.cancelled})


class Job(WorkspaceScoped, Base):
    """One unit of background work (FR-K1). Queue semantics live in app.workers.queue."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s.value}'" for s in JobStatus) + ")", name="status_valid"
        ),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress_range"),
        Index("ix_jobs_status_run_after", "status", "run_after"),
        Index(
            "uq_jobs_workspace_id_dedupe_key",
            "workspace_id",
            "dedupe_key",
            unique=True,
            postgresql_where=text("dedupe_key IS NOT NULL"),
        ),
    )

    # Server defaults throughout: enqueue is a Core INSERT … ON CONFLICT.
    type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False, length=16), server_default=JobStatus.queued.value
    )
    attempts: Mapped[int] = mapped_column(server_default="0")
    max_attempts: Mapped[int] = mapped_column(server_default="5")
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_by: Mapped[str | None] = mapped_column(String(200))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    progress: Mapped[int] = mapped_column(server_default="0")
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # {"code", "message"}
    cancel_requested: Mapped[bool] = mapped_column(server_default="false")
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    # The W3C traceparent of the request or job that queued it (NFR-O2); NULL for the scheduler's.
    trace_parent: Mapped[str | None] = mapped_column(String(55))
