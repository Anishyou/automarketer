"""ProviderRegistry: the one way to call an LLM. Routes, records usage, fails over (FR-L2)."""

import time
from collections.abc import Mapping
from decimal import Decimal
from typing import NamedTuple, TypeVar
from uuid import UUID

import openai
import structlog
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import AppError
from app.core.settings import Settings
from app.domain.usage import UsageRecord
from app.providers.pricing import PRICES, cost_usd
from app.providers.text.base import ProviderError, TextCompletion, TextProvider
from app.providers.text.fake import FakeTextProvider
from app.providers.text.openai import OpenAITextProvider

log = structlog.get_logger()

T = TypeVar("T", bound=BaseModel)


class Route(NamedTuple):
    provider: str
    model: str


class ProviderRegistry:
    def __init__(
        self,
        engine: AsyncEngine,
        *,
        text_providers: Mapping[str, TextProvider],
        default: Route,
        fallback: Route | None = None,
    ) -> None:
        self.engine = engine
        self.text_providers = text_providers
        self.default = default
        self.fallback = fallback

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
    ) -> T:
        """Validated `output` from the LLM; one retry on invalid output, never a partial object."""
        route = self._route(provider, model)
        args = (output, workspace_id, job_id, system, prompt)  # the retry repeats the same request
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
    ) -> tuple[Route, TextCompletion]:
        """One call on `route`, then at most one on the fallback after a retryable error."""
        try:
            return route, await self._call(route, output, workspace_id, job_id, system, prompt)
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
                return fallback, await self._call(
                    fallback, output, workspace_id, job_id, system, prompt
                )
            except ProviderError as exc:
                route, error = fallback, exc
        raise AppError(
            "provider_error",
            502,
            f"The text provider failed ({error.code}).",
            {"provider": route.provider, "model": route.model, "error": error.code},
        )

    async def _call(
        self,
        route: Route,
        output: type[BaseModel],
        workspace_id: UUID,
        job_id: UUID | None,
        system: str,
        prompt: str,
    ) -> TextCompletion:
        """One provider call and its UsageRecord, committed on its own so it survives a rollback."""
        started = time.monotonic()
        error: ProviderError | None = None
        completion = TextCompletion("", 0, 0)
        try:
            completion = await self.text_providers[route.provider].complete_json(
                model=route.model, system=system, prompt=prompt, output=output
            )
        except ProviderError as exc:
            error = exc
        duration_ms = int((time.monotonic() - started) * 1000)
        cost = (
            Decimal(0)
            if error
            else cost_usd(
                route.provider, route.model, completion.input_tokens, completion.output_tokens
            )
        )
        async with AsyncSession(self.engine) as session:
            session.add(
                UsageRecord(
                    workspace_id=workspace_id,
                    job_id=job_id,
                    provider=route.provider,
                    model=route.model,
                    input_tokens=completion.input_tokens,
                    output_tokens=completion.output_tokens,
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
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            cost_usd=str(cost),
            duration_ms=duration_ms,
            error=error.code if error else None,
        )
        if error:
            raise error
        return completion


def build_registry(settings: Settings, engine: AsyncEngine) -> ProviderRegistry:
    if settings.providers == "fake":
        return ProviderRegistry(
            engine, text_providers={"fake": FakeTextProvider()}, default=Route("fake", "fake")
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
    )
