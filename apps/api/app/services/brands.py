"""Brand creation (FR-B1): a brand from a website URL and the crawl job that reads it."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.brands import Brand
from app.domain.jobs import Job
from app.workers.queue import JobQueue


async def create_from_url(db: AsyncSession, workspace_id: uuid.UUID, url: str) -> tuple[Brand, Job]:
    brand = Brand(workspace_id=workspace_id, website_url=url)
    db.add(brand)
    await db.flush()
    # One attempt: a failed crawl (typo, blocked, slow) goes straight to the user's "Try again".
    job = await JobQueue.enqueue(
        db,
        workspace_id=workspace_id,
        type="crawl",
        payload={"brand_id": str(brand.id)},
        max_attempts=1,
    )
    await db.commit()
    return brand, job
