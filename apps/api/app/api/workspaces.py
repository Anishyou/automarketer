"""GET and PATCH /v1/workspaces/{workspace_id}: its settings (FR-A3, FR-E1, FR-L3, FR-L4, FR-N2);
GET …/usage, what was used of each limit (FR-L3); GET …/providers, the AI models it can choose from
(FR-E7)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Self

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from app.api.deps import Db, authorize
from app.api.validation import CONTROL, ZoneName, refuse
from app.core.errors import AppError
from app.core.permissions import Permission
from app.core.settings import CAP_MAX, get_settings
from app.domain.accounts import AiImages, Workspace
from app.providers.registry import Choices, Route, choices
from app.services import quotas, workspaces

router = APIRouter(
    prefix="/v1/workspaces",
    dependencies=[Depends(authorize(read=Permission.view, write=Permission.manage))],
)


Word = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60), refuse(CONTROL)
]
NULLABLE = {"monthly_budget_usd", "timezone", "text_route", "image_route"}


class RouteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Annotated[str, StringConstraints(max_length=32)]
    model: Annotated[str, StringConstraints(max_length=64)]


class WorkspaceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
        | None
    ) = None
    ai_images: AiImages | None = None
    auto_write: StrictBool | None = None
    # null: the instance's own cap. A budget above that cap counts as the cap.
    monthly_budget_usd: Annotated[Decimal, Field(ge=1, le=CAP_MAX, decimal_places=2)] | None = None

    # The zone new brands start in; null: UTC until the browser that adds one says.
    timezone: ZoneName | None = None
    # Which AI writes and which one draws; null: the instance's own choice (FR-E7).
    text_route: RouteIn | None = None
    image_route: RouteIn | None = None
    # Words no post may use, checked in new and edited posts (FR-E5).
    banned_words: Annotated[list[Word], Field(max_length=200)] | None = None

    def changes(self) -> dict[str, Any]:
        """What to set: null means something only for the columns that can be empty."""
        sent = self.model_dump(exclude_unset=True)
        return {k: v for k, v in sent.items() if v is not None or k in NULLABLE}

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.changes():
            raise ValueError("send at least one setting")
        if self.banned_words is not None:
            self.banned_words = list({w.casefold(): w for w in self.banned_words}.values())
        return self


class RouteOut(BaseModel):
    provider: str
    model: str


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    ai_images: AiImages
    auto_write: bool
    monthly_budget_usd: float | None
    timezone: str | None
    banned_words: list[str]
    text_route: RouteOut | None
    image_route: RouteOut | None


class ChoicesOut(BaseModel):
    default: RouteOut
    options: list[RouteOut]


class ProvidersOut(BaseModel):
    text: ChoicesOut
    image: ChoicesOut


class BudgetOut(BaseModel):
    used_usd: float
    limit_usd: float
    max_usd: float  # the most the workspace may set
    resets_at: datetime


class CapOut(BaseModel):
    used: int
    limit: int


class TodayOut(BaseModel):
    posts: CapOut
    renders: CapOut
    requests: CapOut
    resets_at: datetime


class UsageOut(BaseModel):
    """What the workspace used of each limit; months and days are UTC."""

    budget: BudgetOut
    today: TodayOut


def _route(provider: str | None, model: str | None) -> dict[str, str] | None:
    return {"provider": provider, "model": model} if provider and model else None


def _columns(changes: dict[str, Any]) -> dict[str, Any]:
    """The routes as their columns; 422 for one this instance doesn't have (FR-E7, NFR-R7)."""
    found = choices(get_settings())
    for kind in found:
        name = f"{kind}_route"
        if name not in changes:
            continue
        route = changes.pop(name) or {"provider": None, "model": None}
        if route["provider"] is not None and Route(**route) not in found[kind].options:
            supported: dict[str, list[str]] = {}
            for option in found[kind].options:
                supported.setdefault(option.provider, []).append(option.model)
            raise AppError(
                "unsupported_provider",
                422,
                f"Unsupported {kind} provider or model.",
                {"supported": supported},
            )
        changes |= {f"{kind}_provider": route["provider"], f"{kind}_model": route["model"]}
    return changes


def _out(workspace: Workspace) -> WorkspaceOut:
    return WorkspaceOut.model_validate(
        {
            "id": workspace.id,
            "name": workspace.name,
            "ai_images": workspace.ai_images,
            "auto_write": workspace.auto_write,
            "monthly_budget_usd": workspace.monthly_budget_usd,
            "timezone": workspace.timezone,
            "banned_words": workspace.banned_words,
            "text_route": _route(workspace.text_provider, workspace.text_model),
            "image_route": _route(workspace.image_provider, workspace.image_model),
        }
    )


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: uuid.UUID, db: Db) -> WorkspaceOut:
    return _out(await workspaces.get(db, workspace_id))


@router.patch("/{workspace_id}")
async def update_workspace(workspace_id: uuid.UUID, body: WorkspaceIn, db: Db) -> WorkspaceOut:
    return _out(await workspaces.update(db, workspace_id, _columns(body.changes())))


@router.get("/{workspace_id}/usage")
async def get_usage(workspace_id: uuid.UUID, db: Db) -> UsageOut:
    return UsageOut.model_validate(await quotas.usage(db, workspace_id, get_settings()))


@router.get("/{workspace_id}/providers")
async def get_providers(workspace_id: uuid.UUID) -> ProvidersOut:
    def out(found: Choices) -> ChoicesOut:
        return ChoicesOut(
            default=RouteOut(**found.default._asdict()),
            options=[RouteOut(**o._asdict()) for o in found.options],
        )

    found = choices(get_settings())
    return ProvidersOut(text=out(found["text"]), image=out(found["image"]))
