"""Provider routing per workspace (FR-E7, NFR-R7) and failover for images (NFR-R4)."""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.api import workspaces as workspaces_api
from app.core.errors import AppError
from app.providers.image.base import PromptSpec
from app.providers.image.fake import FakeImageProvider
from app.providers.moderation.fake import FakeModerationProvider
from app.providers.registry import ProviderRegistry, Route, build_registry
from app.providers.text.base import ProviderError
from app.providers.text.fake import FakeTextProvider
from tests.conftest import Committed
from tests.helpers import SignIn, as_, real_settings, sql

OK = '{"name": "Nori"}'
LUNA = Route("openai", "gpt-6-luna")
SONNET = Route("anthropic", "claude-sonnet-5-6")
OPENAI_IMAGE = Route("openai", "gpt-image-2.6-flare")
CORE = Route("stability", "stable-image-core")


class Dish(BaseModel):
    name: str


class DrawsOnly(FakeImageProvider):
    edits = False


def down() -> ProviderError:
    return ProviderError("http_503", retryable=True)


class Rig:
    def __init__(self, engine: AsyncEngine, workspace_id: uuid.UUID, **routes: Any) -> None:
        self.engine, self.workspace_id = engine, workspace_id
        self.openai, self.anthropic = FakeTextProvider(), FakeTextProvider()
        self.openai_image, self.stability = FakeImageProvider(), DrawsOnly()
        self.registry = ProviderRegistry(
            engine,
            text_providers={"openai": self.openai, "anthropic": self.anthropic},
            default=LUNA,
            image_providers={"openai": self.openai_image, "stability": self.stability},
            image_route=OPENAI_IMAGE,
            moderation=FakeModerationProvider(),
            **routes,
        )

    async def choose(self, kind: str, route: Route) -> None:
        await sql(
            self.engine,
            f"UPDATE workspaces SET {kind}_provider = :p, {kind}_model = :m WHERE id = :i",  # noqa: S608
            p=route.provider,
            m=route.model,
            i=self.workspace_id,
        )

    async def write(self) -> str:
        dish = await self.registry.structured(
            Dish, workspace_id=self.workspace_id, system="S", prompt="P"
        )
        return dish.name

    async def draw(self) -> Route:
        batch = await self.registry.images(
            PromptSpec(subject="Soup"), workspace_id=self.workspace_id
        )
        return Route(batch.provider, batch.model)

    async def usage(self) -> list[tuple[Route, str | None, float]]:
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                text(
                    "SELECT provider, model, error, cost_usd FROM usage_records"
                    " WHERE workspace_id = :w ORDER BY created_at, id"
                ),
                {"w": self.workspace_id},
            )
            return [(Route(r[0], r[1]), r[2], float(r[3])) for r in rows]


async def test_fr_e7_a_workspace_writes_with_the_model_it_chose(committed: Committed) -> None:
    rig = Rig(committed.engine, committed.workspace_id)
    rig.openai.script.append(OK)
    assert await rig.write() == "Nori"
    await rig.choose("text", SONNET)
    rig.anthropic.script.append(OK)
    assert await rig.write() == "Nori"
    assert [c["model"] for c in rig.anthropic.calls] == ["claude-sonnet-5-6"]
    assert [u[0] for u in await rig.usage()] == [LUNA, SONNET]


async def test_fr_e7_a_choice_the_instance_lost_uses_its_own_route(
    committed: Committed, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = Rig(committed.engine, committed.workspace_id)
    await rig.choose("text", Route("anthropic", "claude-retired"))
    await rig.choose("image", Route("stability", "stable-image-retired"))
    rig.openai.script.append(OK)
    assert await rig.write() == "Nori"
    assert await rig.draw() == OPENAI_IMAGE
    assert capsys.readouterr().out.count("provider_choice_unavailable") == 2


async def test_nfr_r4_a_workspace_on_the_fallback_model_fails_over_to_the_default(
    committed: Committed,
) -> None:
    rig = Rig(committed.engine, committed.workspace_id, fallback=SONNET)
    await rig.choose("text", SONNET)
    rig.anthropic.script.append(down())
    rig.openai.script.append(OK)
    assert await rig.write() == "Nori"
    assert [u[:2] for u in await rig.usage()] == [(SONNET, "http_503"), (LUNA, None)]


async def test_nfr_r4_images_fail_over_once_and_both_calls_are_recorded(
    committed: Committed,
) -> None:
    rig = Rig(committed.engine, committed.workspace_id, image_fallback=CORE)
    rig.openai_image.script.append(down())
    assert await rig.draw() == CORE
    assert [u[:2] for u in await rig.usage()] == [(OPENAI_IMAGE, "http_503"), (CORE, None)]
    # Both down: the error names the last one, and nothing is asked a third time.
    rig.openai_image.script.append(down())
    rig.stability.script.append(down())
    with pytest.raises(AppError) as exc:
        await rig.draw()
    assert (exc.value.code, exc.value.details["provider"]) == ("provider_error", "stability")
    assert len(await rig.usage()) == 4


async def test_nfr_r4_without_an_image_fallback_a_failure_stays_one(committed: Committed) -> None:
    rig = Rig(committed.engine, committed.workspace_id)
    await rig.choose("image", CORE)
    rig.stability.script.append(down())
    with pytest.raises(AppError):
        await rig.draw()
    assert rig.openai_image.calls == []


async def test_nfr_r4_an_image_request_that_is_wrong_never_fails_over(committed: Committed) -> None:
    rig = Rig(committed.engine, committed.workspace_id, image_fallback=CORE)
    rig.openai_image.script.append(ProviderError("http_400", retryable=False))
    with pytest.raises(AppError):
        await rig.draw()
    assert rig.stability.calls == []


async def test_fr_e7_a_photo_is_edited_by_a_provider_that_can(committed: Committed) -> None:
    rig = Rig(committed.engine, committed.workspace_id)
    await rig.choose("image", CORE)
    assert await rig.draw() == CORE
    drawn = await FakeImageProvider().generate(model="m", prompt="p", aspect="1:1", n=1, seed=1)
    batch = await rig.registry.edit_image(
        "brighter",
        image=drawn.images[0].data,
        mask=None,
        size=(256, 256),
        workspace_id=rig.workspace_id,
    )
    assert Route(batch.provider, batch.model) == OPENAI_IMAGE


async def test_fr_l2_images_a_failed_batch_drew_are_recorded_with_their_price(
    committed: Committed,
) -> None:
    rig = Rig(committed.engine, committed.workspace_id, image_fallback=OPENAI_IMAGE)
    await rig.choose("image", CORE)
    rig.stability.script.append(ProviderError("http_429", retryable=True, output_tokens=2))
    assert await rig.draw() == OPENAI_IMAGE
    assert (await rig.usage())[0] == (CORE, "http_429", 0.06)


async def test_nfr_r4_a_refused_text_goes_to_the_fallback_and_is_recorded(
    committed: Committed,
) -> None:
    rig = Rig(committed.engine, committed.workspace_id, fallback=SONNET)
    rig.openai.script.append(ProviderError("refused", retryable=True, input_tokens=1_000_000))
    rig.anthropic.script.append(OK)
    assert await rig.write()
    assert [(u[1], u[2] > 0) for u in await rig.usage()][0] == ("refused", True)


async def test_fr_e7_the_registry_has_the_providers_whose_key_is_set() -> None:
    engine = create_async_engine("postgresql+asyncpg://u:p@localhost/none")
    try:
        registry = build_registry(
            real_settings(
                anthropic_api_key="a-key",
                stability_api_key="s-key",
                text_provider="anthropic",
                text_model="claude-sonnet-5-6",
                image_provider="stability",
                image_model="stable-image-core",
                image_fallback_provider="openai",
                image_fallback_model="gpt-image-2.6-flare",
            ),
            engine,
        )
        assert set(registry.text_providers) == {"openai", "anthropic"}
        assert set(registry.image_providers) == {"openai", "stability"}
        assert registry.default == SONNET
        assert (registry.image_route, registry.image_fallback) == (CORE, OPENAI_IMAGE)
        assert registry.edit_route == OPENAI_IMAGE
    finally:
        await engine.dispose()


@pytest.fixture
async def admin(auth_client: AsyncClient, sign_in: SignIn) -> AsyncClient:
    auth_client.headers.update(as_(await sign_in("admin")))
    return auth_client


def both(monkeypatch: pytest.MonkeyPatch, **settings: Any) -> None:
    monkeypatch.setattr(workspaces_api, "get_settings", lambda: real_settings(**settings))


async def test_nfr_r7_an_unsupported_choice_is_422_with_the_supported_ones(
    admin: AsyncClient, workspace: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    both(monkeypatch, anthropic_api_key="a-key")
    url = f"/v1/workspaces/{workspace.id}"
    for body in (
        {"text_route": {"provider": "gemini", "model": "gemini-pro"}},
        {"text_route": {"provider": "anthropic", "model": "gpt-6-luna"}},
    ):
        r = await admin.patch(url, json={"name": "New name", **body})
        assert (r.status_code, r.json()["error"]["code"]) == (422, "unsupported_provider")
        supported = r.json()["error"]["details"]["supported"]
        assert set(supported) == {"openai", "anthropic"}
        assert "claude-sonnet-5-6" in supported["anthropic"]
    # No key for Stability here, so it isn't offered and can't be chosen.
    r = await admin.patch(url, json={"image_route": CORE._asdict()})
    assert r.status_code == 422
    assert set(r.json()["error"]["details"]["supported"]) == {"openai"}
    saved = (await admin.get(url)).json()
    assert (saved["name"] != "New name", saved["text_route"]) == (True, None)


async def test_fr_e7_a_workspace_chooses_and_goes_back_to_the_standard_one(
    admin: AsyncClient, workspace: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    both(monkeypatch, anthropic_api_key="a-key", stability_api_key="s-key")
    url = f"/v1/workspaces/{workspace.id}"
    offered = (await admin.get(f"{url}/providers")).json()
    assert offered["text"]["default"] == LUNA._asdict()
    assert SONNET._asdict() in offered["text"]["options"]
    assert CORE._asdict() in offered["image"]["options"]
    chosen = {"text_route": SONNET._asdict(), "image_route": CORE._asdict()}
    r = await admin.patch(url, json=chosen)
    assert r.status_code == 200
    assert {k: r.json()[k] for k in chosen} == chosen
    r = await admin.patch(url, json={"text_route": None})
    assert (r.json()["text_route"], r.json()["image_route"]) == (None, CORE._asdict())


async def test_fr_e7_fake_mode_offers_only_the_fake(admin: AsyncClient, workspace: Any) -> None:
    offered = (await admin.get(f"/v1/workspaces/{workspace.id}/providers")).json()
    fake = {"provider": "fake", "model": "fake"}
    assert offered == {k: {"default": fake, "options": [fake]} for k in ("text", "image")}
