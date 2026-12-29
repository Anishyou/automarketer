"""A video post's script and template (FR-F3, FR-F7): read them, look at one scene before the
render, and render again."""

import uuid
from typing import Annotated, Self

from fastapi import APIRouter, Depends, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.deps import Db, authorize
from app.api.posts import Access, PostOut, access, post_outs
from app.api.validation import CONTROL, refuse
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.posts import Post
from app.domain.strategy import Platform
from app.domain.video import VideoScene, VideoScript
from app.providers.video.templates import Template, templates
from app.services import review, video_render, video_script
from app.services.video_script import CAPTION_MAX, MAX_SCENES, MIN_SCENES, VOICE_MAX

router = APIRouter(prefix="/v1/posts", dependencies=[Depends(access)])
# A POST only for its body: it changes nothing, so a viewer may draw a frame.
view = authorize(read=Permission.view, write=Permission.view, resource=Post)
preview_router = APIRouter(prefix="/v1/posts", dependencies=[Depends(view)])


def _known(value: str) -> str:
    if value not in templates():
        raise ValueError(f"must be one of {', '.join(templates())}")
    return value


def _few_words(value: str | None) -> str | None:
    """Blank is no text."""
    return video_script.few_words(value) or None if value is not None else None


Text = Annotated[str, refuse(CONTROL)] | None
TemplateId = Annotated[str, AfterValidator(_known)]


class TemplateOut(BaseModel):
    id: str
    label: str
    description: str

    @classmethod
    def of(cls, t: Template) -> Self:
        return cls(id=t.id, label=t.label, description=t.description)


class SceneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: uuid.UUID
    caption: Annotated[Text, AfterValidator(_few_words)] = Field(
        default=None, max_length=CAPTION_MAX
    )
    voice_over: Text = Field(default=None, max_length=VOICE_MAX)


class VideoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    template: TemplateId
    scenes: list[SceneIn] = Field(min_length=MIN_SCENES, max_length=MAX_SCENES)


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template: TemplateId
    scene: SceneIn


class VideoOut(BaseModel):
    platform: Platform
    aspect: str
    template: str
    templates: list[TemplateOut]
    scenes: list[VideoScene]


@router.get("/{post_id}/video")
async def get_video(post_id: uuid.UUID, access: Access, db: Db) -> VideoOut:
    """409 `not_a_video` for a post without a slideshow."""
    platform, aspect, script = await video_render.read(db, access.workspace_id, post_id)
    return VideoOut(
        platform=platform,
        aspect=aspect,
        template=script.template,
        templates=[TemplateOut.of(t) for t in templates().values()],
        scenes=script.scenes,
    )


@router.post("/{post_id}/video", status_code=202)
async def render_video(post_id: uuid.UUID, body: VideoIn, access: Access, db: Db) -> PostOut:
    """Renders the video again; the post waits in `generating` for its `pending_job_id`."""
    script = VideoScript(
        template=body.template, scenes=[VideoScene(**s.model_dump()) for s in body.scenes]
    )
    post = await review.rerender(
        db, access.workspace_id, access.user_id, post_id, body.base_version, script
    )
    return (await post_outs(db, [post]))[0]


@preview_router.post(
    "/{post_id}/video/preview",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
async def preview_frame(
    post_id: uuid.UUID,
    body: PreviewIn,
    member: Annotated[Membership, Depends(view)],
    db: Db,
    request: Request,
) -> Response:
    """FR-F7: one scene as the video will show it, as a PNG. Nothing is stored."""
    frame = await video_render.preview(
        db,
        request.app.state.storage,
        member.workspace_id,
        post_id,
        body.template,
        VideoScene(**body.scene.model_dump()),
    )
    return Response(frame, media_type="image/png", headers={"Cache-Control": "no-store"})
