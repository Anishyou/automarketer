"""The "noop" job: sleeps through `steps` steps. Exercises progress, cancel and shutdown."""

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from app.workers.queue import JobContext


class NoopPayload(BaseModel):
    steps: int = Field(1, ge=1, le=1000)
    step_seconds: float = Field(0, ge=0, le=60)


async def run(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    p = NoopPayload.model_validate(payload)
    for i in range(1, p.steps + 1):
        await ctx.raise_if_cancelled()
        await asyncio.sleep(p.step_seconds)
        await ctx.set_progress(round(100 * i / p.steps))
    return {"steps": p.steps}
