"""ProviderRegistry: the one way to call an LLM, an image model or content moderation. Routes,
records usage, fails over (text, FR-L2), limits concurrent image calls per workspace and provider
(NFR-P5) and moderates every image prompt first (NFR-S10)."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from typing import NamedTuple, Protocol, TypeVar
from uuid import UUID

import openai
import structlog
from opentelemetry.trace import SpanKind
from pydantic import BaseModel, ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from app.core import tracing
from app.core.errors import AppError
from app.core.settings import CAP_BUDGET_DEFAULT, CAP_REQUESTS_DEFAULT, Settings
from app.domain.calendar import CalendarSlot
from app.domain.usage import UsageRecord
from app.providers.image.base import (
    GeneratedImage,
    ImageProvider,
    ImageResult,
    PromptSpec,
    build_edit_prompt,
    build_prompt,
)
from app.providers.image.fake import FakeImageProvider
from app.providers.image.openai import OpenAIImageProvider
from app.providers.moderation.base import ModerationProvider, ModerationResult
from app.providers.moderation.fake import FakeModerationProvider
from app.providers.moderation.openai import OpenAIModerationProvider
from app.providers.pricing import IMAGE_PRICES, PRICES, cost_usd
from app.providers.text.base import ProviderError, TextCompletion, TextProvider
from app.providers.text.fake import FakeTextProvider
from app.providers.text.openai import OpenAITextProvider
from app.services import quotas

log = structlog.get_logger()

T = TypeVar("T", bound=BaseModel)

SLOT_POLL_SECONDS = 0.25


# The calendar slot whose post the calls serve (FR-L6), set by `serving`.
_serving: ContextVar[UUID | None] = ContextVar("serving_slot", default=None)


@contextmanager
def serving(slot_id: UUID) -> Iterator[None]:
    """The calls made inside count towards the cost of this slot's post."""
    token = _serving.set(slot_id)
    try:
        yield
    finally:
        _serving.reset(token)


class _Usage(Protocol):
    @property
    def input_tokens(self) -> int: ...
    @property
    def output_tokens(self) -> int: ...


U = TypeVar("U", bound=_Usage)


class Route(NamedTuple):
    provider: str
    model: str


@dataclass(frozen=True)
class ImageBatch:
    provider: str
    model: str
    prompt: str  # exactly what was sent: build_prompt(spec)
    images: list[GeneratedImage]


class ProviderRegistry:
    def __init__(
        self,
        engine: AsyncEngine,
        *,
        text_providers: Mapping[str, TextProvider],
        default: Route,
        fallback: Route | None = None,
        image_providers: Mapping[str, ImageProvider] | None = None,
        image_route: Route | None = None,
        image_workspace_limit: int = 2,
        image_provider_limit: int = 4,
        moderation: ModerationProvider | None = None,
        requests_per_day: int = CAP_REQUESTS_DEFAULT,
        budget_usd_per_month: Decimal = CAP_BUDGET_DEFAULT,
    ) -> None:
        self.engine = engine
        self.text_providers = text_providers
        self.default = default
        self.fallback = fallback
        self.image_providers: Mapping[str, ImageProvider] = image_providers or {}
        self.image_route = image_route
        self.image_workspace_limit = image_workspace_limit
        self.image_provider_limit = image_provider_limit
        self.moderation = moderation
        self.requests_per_day = requests_per_day
        self.budget_usd_per_month = budget_usd_per_month

    async def structured(
        self,
        output: type[T],
        *,
        workspace_id: UUID,
        system: str,
        prompt: str,
        job_id: UUID | None = None,
        provider: str | None = None,
        model: str | None = None,
        image: bytes | None = None,
    ) -> T:
        """Validated `output` from the LLM, about `image` (a JPEG) when there is one; one retry on
        invalid output, never a partial object."""
        route = self._route(provider, model)
        args = (
            output,
            workspace_id,
            job_id,
            system,
            prompt,
            image,
        )  # the retry repeats the same request
        for attempt in (1, 2):
            route_used, completion = await self._complete(route, *args)
            try:
                return output.model_validate_json(completion.text)
            except ValidationError:
                log.warning(
                    "provider_invalid_output",
                    provider=route_used.provider,
                    model=route_used.model,
                    attempt=attempt,
                )
        raise AppError(
            "provider_invalid_output",
            502,
            "The text provider returned output that does not match the expected format, twice.",
        )

    def _route(self, provider: str | None, model: str | None) -> Route:
        if provider is None:
            route = self.default
        elif model is None and provider == self.default.provider:
            route = Route(provider, self.default.model)
        else:
            route = Route(provider, model or "")
        if route.provider not in self.text_providers or route not in PRICES:
            supported = {
                name: sorted(m for p, m in PRICES if p == name) for name in self.text_providers
            }
            raise AppError(
                "unsupported_provider",
                422,
                "Unsupported text provider or model.",
                {"supported": supported},
            )
        return route

    async def _complete(
        self,
        route: Route,
        output: type[BaseModel],
        workspace_id: UUID,
        job_id: UUID | None,
        system: str,
        prompt: str,
        image: bytes | None,
    ) -> tuple[Route, TextCompletion]:
        """One call on `route`, then at most one on the fallback after a retryable error."""
        try:
            return route, await self._text_call(
                route, output, workspace_id, job_id, system, prompt, image
            )
        except ProviderError as exc:
            error = exc
        fallback = self.fallback
        if error.retryable and fallback is not None and fallback != route:
            log.warning(
                "provider_fallback",
                from_provider=route.provider,
                from_model=route.model,
                to_provider=fallback.provider,
                to_model=fallback.model,
                error=error.code,
            )
            try:
                return fallback, await self._text_call(
                    fallback, output, workspace_id, job_id, system, prompt, image
                )
            except ProviderError as exc:
                route, error = fallback, exc
        raise AppError(
            "provider_error",
            502,
            f"The text provider failed ({error.code}).",
            {"provider": route.provider, "model": route.model, "error": error.code},
        )

    async def _text_call(
        self,
        route: Route,
        output: type[BaseModel],
        workspace_id: UUID,
        job_id: UUID | None,
        system: str,
        prompt: str,
        image: bytes | None,
    ) -> TextCompletion:
        # Charged before the coroutine exists, so a refused request never reaches the provider.
        await self._admit(workspace_id)
        request = self.text_providers[route.provider].complete_json(
            model=route.model, system=system, prompt=prompt, output=output, image=image
        )
        return await self._call(route, workspace_id, job_id, request, PRICES)

    async def images(
        self, spec: PromptSpec, *, workspace_id: UUID, job_id: UUID | None = None
    ) -> ImageBatch:
        """`spec.n` images from the image route."""
        return await self._image_call(
            build_prompt(spec),
            lambda provider, model, prompt: provider.generate(
                model=model, prompt=prompt, aspect=spec.aspect, n=spec.n, seed=spec.seed
            ),
            workspace_id=workspace_id,
            job_id=job_id,
        )

    async def edit_image(
        self,
        instruction: str,
        *,
        image: bytes,
        mask: bytes | None,
        size: tuple[int, int],
        workspace_id: UUID,
        job_id: UUID | None = None,
    ) -> ImageBatch:
        """One image: `image` changed as `instruction` says (FR-C4)."""
        return await self._image_call(
            build_edit_prompt(instruction, masked=mask is not None),
            lambda provider, model, prompt: provider.edit(
                model=model, prompt=prompt, image=image, mask=mask, size=size
            ),
            workspace_id=workspace_id,
            job_id=job_id,
        )

    async def _image_call(
        self,
        prompt: str,
        ask: Callable[[ImageProvider, str, str], Awaitable[ImageResult]],
        *,
        workspace_id: UUID,
        job_id: UUID | None,
    ) -> ImageBatch:
        """Moderates the prompt, then calls the image route. A workspace slot and then a provider
        slot are held for the whole call; they are Postgres advisory locks, so the limits hold
        across processes."""
        route = self.image_route
        if route is None or route.provider not in self.image_providers or route not in IMAGE_PRICES:
            raise AppError("unsupported_provider", 422, "Unsupported image provider or model.")
        try:
            verdict = await self.moderate(text=prompt)
        except ProviderError as exc:
            raise AppError(
                "provider_error",
                502,
                f"The moderation provider failed ({exc.code}).",
                {"error": exc.code},
            ) from None
        if verdict.flagged:
            raise AppError(
                "prompt_rejected",
                422,
                "The image prompt was rejected by content moderation.",
                {"categories": verdict.categories},
            )
        provider = self.image_providers[route.provider]
        async with self.engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            try:
                await _take_slot(conn, f"image:ws:{workspace_id}", self.image_workspace_limit)
                await _take_slot(
                    conn, f"image:provider:{route.provider}", self.image_provider_limit
                )
                await self._admit(workspace_id)
                request = ask(provider, route.model, prompt)
                result = await self._call(route, workspace_id, job_id, request, IMAGE_PRICES)
            except ProviderError as exc:
                error = exc
            else:
                return ImageBatch(route.provider, route.model, prompt, result.images)
            finally:
                await _release_slots(conn)
        raise AppError(
            "provider_error",
            502,
            f"The image provider failed ({error.code}).",
            {"provider": route.provider, "model": route.model, "error": error.code},
        )

    async def moderate(
        self, *, text: str | None = None, image: bytes | None = None
    ) -> ModerationResult:
        """One moderation call; free, so no UsageRecord. Raises ProviderError when it fails."""
        if self.moderation is None:
            raise AppError("unsupported_provider", 422, "No moderation provider is configured.")
        with tracing.span("moderation", SpanKind.CLIENT):
            result = await self.moderation.moderate(text=text, image=image)
        log.info(
            "content_moderated",
            kind="image" if image is not None else "text",
            flagged=result.flagged,
            categories=result.categories,
        )
        return result

    async def _admit(self, workspace_id: UUID) -> None:
        """Refuses a paid call over the monthly budget or the daily requests cap (FR-L3)."""
        await quotas.check_budget(self.engine, workspace_id, self.budget_usd_per_month)
        await quotas.charge(self.engine, workspace_id, "requests", self.requests_per_day)

    async def _call(
        self,
        route: Route,
        workspace_id: UUID,
        job_id: UUID | None,
        request: Awaitable[U],
        prices: dict[tuple[str, str], tuple[Decimal, Decimal]],
    ) -> U:
        """One provider call and its UsageRecord, committed on its own so it survives a rollback."""
        started = time.monotonic()
        error: ProviderError | None = None
        result: U | None = None
        try:
            with tracing.span(
                f"{route.provider} {route.model}",
                SpanKind.CLIENT,
                gen_ai__provider__name=route.provider,
                gen_ai__request__model=route.model,
            ):
                result = await request
        except ProviderError as exc:
            error = exc
        duration_ms = int((time.monotonic() - started) * 1000)
        input_tokens = result.input_tokens if result else 0
        output_tokens = result.output_tokens if result else 0
        cost = (
            Decimal(0)
            if error
            else cost_usd(route.provider, route.model, input_tokens, output_tokens, prices=prices)
        )
        async with AsyncSession(self.engine) as session:
            # NULL when the slot is gone by now: the calendar can be planned again meanwhile.
            slot_id = await session.scalar(
                select(CalendarSlot.id).where(CalendarSlot.id == _serving.get())
            )
            session.add(
                UsageRecord(
                    workspace_id=workspace_id,
                    job_id=job_id,
                    slot_id=slot_id,
                    provider=route.provider,
                    model=route.model,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cost_usd=cost,
                    duration_ms=duration_ms,
                    error=error.code if error else None,
                )
            )
            await session.commit()
        log.info(
            "provider_call",
            provider=route.provider,
            model=route.model,
            workspace_id=str(workspace_id),
            job_id=str(job_id) if job_id else None,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=str(cost),
            duration_ms=duration_ms,
            error=error.code if error else None,
        )
        if error:
            raise error
        assert result is not None
        return result


async def _take_slot(conn: AsyncConnection, prefix: str, limit: int) -> None:
    """Locks one of the keys `prefix:0..limit-1`, polling until one is free."""
    while True:
        for i in range(limit):
            if await conn.scalar(
                text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"),
                {"key": f"{prefix}:{i}"},
            ):
                return
        await asyncio.sleep(SLOT_POLL_SECONDS)


async def _release_slots(conn: AsyncConnection) -> None:
    """Session locks outlive a connection's return to the pool, so when the unlock fails (a
    cancelled query, a broken connection) the connection is closed and Postgres frees them."""
    try:
        await conn.execute(text("SELECT pg_advisory_unlock_all()"))
    except BaseException as exc:
        await conn.invalidate()
        if not isinstance(exc, Exception):
            raise  # a cancellation stays a cancellation; otherwise the call's own outcome wins


def build_registry(settings: Settings, engine: AsyncEngine) -> ProviderRegistry:
    if settings.providers == "fake":
        return ProviderRegistry(
            engine,
            text_providers={"fake": FakeTextProvider()},
            default=Route("fake", "fake"),
            image_providers={"fake": FakeImageProvider()},
            image_route=Route("fake", "fake"),
            moderation=FakeModerationProvider(),
            requests_per_day=settings.cap_requests_per_day,
            budget_usd_per_month=settings.cap_budget_usd_per_month,
        )
    key = settings.openai_api_key
    client = openai.AsyncOpenAI(
        api_key=key.get_secret_value() if key else None, max_retries=2, timeout=60.0
    )
    fallback = None
    if settings.text_fallback_provider and settings.text_fallback_model:
        fallback = Route(settings.text_fallback_provider, settings.text_fallback_model)
    return ProviderRegistry(
        engine,
        text_providers={"openai": OpenAITextProvider(client)},
        default=Route(settings.text_provider, settings.text_model),
        fallback=fallback,
        image_providers={"openai": OpenAIImageProvider(client)},
        image_route=Route("openai", settings.image_model),
        moderation=OpenAIModerationProvider(client),
        requests_per_day=settings.cap_requests_per_day,
        budget_usd_per_month=settings.cap_budget_usd_per_month,
    )
