"""ProviderRegistry: the one way to call an LLM, an image model or content moderation. Routes,
records usage, fails over (NFR-R4), limits concurrent image calls per workspace and provider
(NFR-P5) and moderates every image prompt first (NFR-S10). A workspace may choose its own text and
image route among the instance's (FR-E7)."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, NamedTuple, Protocol, TypeVar
from uuid import UUID

import anthropic
import openai
import structlog
from opentelemetry.trace import SpanKind
from pydantic import BaseModel, ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from app.core import tracing
from app.core.errors import AppError
from app.core.settings import (
    CAP_BUDGET_DEFAULT,
    CAP_REQUESTS_DEFAULT,
    IMAGE_MODEL_DEFAULT,
    PROVIDER_KEYS,
    Settings,
)
from app.domain.accounts import Workspace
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
from app.providers.image.stability import StabilityImageProvider
from app.providers.moderation.base import ModerationProvider, ModerationResult
from app.providers.moderation.fake import FakeModerationProvider
from app.providers.moderation.openai import OpenAIModerationProvider
from app.providers.pricing import IMAGE_PRICES, PRICES, cost_usd
from app.providers.text.anthropic import AnthropicTextProvider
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


Kind = Literal["text", "image"]


@dataclass(frozen=True)
class Choices:
    """What a workspace can choose from for one kind of call (FR-E7)."""

    default: Route
    options: list[Route]


def choices(settings: Settings) -> dict[Kind, Choices]:
    """The routes of this instance: every priced model of a provider it has a key for."""
    if settings.providers == "fake":
        fake = Route("fake", "fake")
        return {"text": Choices(fake, [fake]), "image": Choices(fake, [fake])}

    def options(prices: Mapping[tuple[str, str], object]) -> list[Route]:
        return [
            Route(p, m) for p, m in prices if p != "fake" and getattr(settings, PROVIDER_KEYS[p])
        ]

    return {
        "text": Choices(Route(settings.text_provider, settings.text_model), options(PRICES)),
        "image": Choices(
            Route(settings.image_provider, settings.image_model), options(IMAGE_PRICES)
        ),
    }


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
        image_fallback: Route | None = None,
        edit_route: Route | None = None,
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
        self.image_fallback = image_fallback
        self.edit_route = edit_route or image_route  # for photos when no other route edits them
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
        route = await self._route(workspace_id, provider, model)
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

    async def _chosen(
        self,
        workspace_id: UUID,
        kind: Kind,
        providers: Mapping[str, object],
        prices: Mapping[tuple[str, str], object],
    ) -> Route | None:
        """The workspace's own route; None without one, or when this instance no longer has it."""
        columns = (
            (Workspace.text_provider, Workspace.text_model)
            if kind == "text"
            else (Workspace.image_provider, Workspace.image_model)
        )
        async with self.engine.connect() as conn:
            row = (await conn.execute(select(*columns).where(Workspace.id == workspace_id))).first()
        if row is None or row[0] is None or row[1] is None:
            return None
        route = Route(row[0], row[1])
        if route.provider in providers and route in prices:
            return route
        log.warning(
            "provider_choice_unavailable",
            workspace_id=str(workspace_id),
            provider=route.provider,
            model=route.model,
        )
        return None

    async def _route(self, workspace_id: UUID, provider: str | None, model: str | None) -> Route:
        if provider is None:
            chosen = await self._chosen(workspace_id, "text", self.text_providers, PRICES)
            route = chosen or self.default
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
        fallback = _next(route, self.fallback, self.default)
        if error.retryable and fallback is not None:
            _log_fallback(route, fallback, error)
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
        """`spec.n` images from the workspace's image route."""
        return await self._image_call(
            await self._image_routes(workspace_id, edit=False),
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
            await self._image_routes(workspace_id, edit=True),
            build_edit_prompt(instruction, masked=mask is not None),
            lambda provider, model, prompt: provider.edit(
                model=model, prompt=prompt, image=image, mask=mask, size=size
            ),
            workspace_id=workspace_id,
            job_id=job_id,
        )

    async def _image_routes(self, workspace_id: UUID, *, edit: bool) -> list[Route]:
        """The route to call, then the one to fail over to, if any. For an edit, only routes that
        can edit a photo, else the edit route."""
        route = (
            await self._chosen(workspace_id, "image", self.image_providers, IMAGE_PRICES)
            or self.image_route
        )
        if route is None:
            return []
        routes = [r for r in (route, _next(route, self.image_fallback, self.image_route)) if r]
        if not edit:
            return routes
        able = [
            r
            for r in routes
            if r.provider in self.image_providers and self.image_providers[r.provider].edits
        ]
        return able or ([self.edit_route] if self.edit_route else [])

    async def _image_call(
        self,
        routes: list[Route],
        prompt: str,
        ask: Callable[[ImageProvider, str, str], Awaitable[ImageResult]],
        *,
        workspace_id: UUID,
        job_id: UUID | None,
    ) -> ImageBatch:
        """Moderates the prompt, then calls the first route, and the second after a retryable error.
        A workspace slot and then a provider slot are held for each whole call; they are Postgres
        advisory locks, so the limits hold across processes."""
        if not routes or any(
            r.provider not in self.image_providers or r not in IMAGE_PRICES for r in routes
        ):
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
        for i, route in enumerate(routes):
            try:
                result = await self._image_attempt(route, prompt, ask, workspace_id, job_id)
                return ImageBatch(route.provider, route.model, prompt, result.images)
            except ProviderError as exc:
                error = exc
            if not error.retryable or i + 1 == len(routes):
                break
            _log_fallback(route, routes[i + 1], error)
        raise AppError(
            "provider_error",
            502,
            f"The image provider failed ({error.code}).",
            {"provider": route.provider, "model": route.model, "error": error.code},
        )

    async def _image_attempt(
        self,
        route: Route,
        prompt: str,
        ask: Callable[[ImageProvider, str, str], Awaitable[ImageResult]],
        workspace_id: UUID,
        job_id: UUID | None,
    ) -> ImageResult:
        async with self.engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            try:
                await _take_slot(conn, f"image:ws:{workspace_id}", self.image_workspace_limit)
                await _take_slot(
                    conn, f"image:provider:{route.provider}", self.image_provider_limit
                )
                await self._admit(workspace_id)
                request = ask(self.image_providers[route.provider], route.model, prompt)
                return await self._call(route, workspace_id, job_id, request, IMAGE_PRICES)
            finally:
                await _release_slots(conn)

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


def _next(route: Route, fallback: Route | None, default: Route | None) -> Route | None:
    """Where a failed call on `route` goes: nowhere unless a fallback is configured (NFR-R4). A
    workspace that chose the fallback itself fails over to the instance's own route."""
    if fallback is None:
        return None
    return next((r for r in (fallback, default) if r is not None and r != route), None)


def _log_fallback(route: Route, to: Route, error: ProviderError) -> None:
    log.warning(
        "provider_fallback",
        from_provider=route.provider,
        from_model=route.model,
        to_provider=to.provider,
        to_model=to.model,
        error=error.code,
    )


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
    text_providers: dict[str, TextProvider] = {"openai": OpenAITextProvider(client)}
    if settings.anthropic_api_key:
        text_providers["anthropic"] = AnthropicTextProvider(
            anthropic.AsyncAnthropic(
                api_key=settings.anthropic_api_key.get_secret_value(), max_retries=2, timeout=60.0
            )
        )
    image_providers: dict[str, ImageProvider] = {"openai": OpenAIImageProvider(client)}
    if settings.stability_api_key:
        image_providers["stability"] = StabilityImageProvider(settings.stability_api_key)
    found = choices(settings)
    fallback = image_fallback = None
    if settings.text_fallback_provider and settings.text_fallback_model:
        fallback = Route(settings.text_fallback_provider, settings.text_fallback_model)
    if settings.image_fallback_provider and settings.image_fallback_model:
        image_fallback = Route(settings.image_fallback_provider, settings.image_fallback_model)
    image_route = found["image"].default
    return ProviderRegistry(
        engine,
        text_providers=text_providers,
        default=found["text"].default,
        fallback=fallback,
        image_providers=image_providers,
        image_route=image_route,
        image_fallback=image_fallback,
        # OPENAI_API_KEY is always there with PROVIDERS=real, and only OpenAI edits photos.
        edit_route=image_route
        if image_providers[image_route.provider].edits
        else Route("openai", IMAGE_MODEL_DEFAULT),
        moderation=OpenAIModerationProvider(client),
        requests_per_day=settings.cap_requests_per_day,
        budget_usd_per_month=settings.cap_budget_usd_per_month,
    )
