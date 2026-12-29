"""Assets (FR-C1..C5, FR-E3): uploads, rights-confirmed crawled images and generated images with
their derived set, reads, edits, soft delete and restore. Every query is filtered by
(id, workspace_id)."""

import asyncio
import contextlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import unquote, urlsplit

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.validation import CONTROL
from app.core.errors import AppError
from app.core.safe_http import SafeHttpClient
from app.core.settings import get_settings
from app.domain.assets import Asset
from app.domain.video import VideoScene, VideoScript
from app.providers.storage.base import Storage
from app.providers.storage.keys import asset_key
from app.providers.video.base import RenderedVideo
from app.providers.video.templates import DEFAULT
from app.services import asset_media
from app.services.asset_media import Rendition
from app.services.overlay import Overlaid
from app.workers.queue import JobQueue

log = structlog.get_logger()

ALT_MAX = 250  # what a post takes; a library alt text may be longer
RESTORE_WINDOW = timedelta(days=30)
URL_EXPIRES_IN = 900
# The video_render job's marker on the videos it stores (FR-F1), whatever provider rendered them.
RENDER_PROVIDER = "video_render"
RENDER_MODEL = "slideshow"
# A post's overlay composite (FR-E4): a child of its base, never listed as a rendition.
OVERLAY = "overlay"
# The base columns a composite keeps unchanged: its provenance, rights and AI flag.
OVERLAY_COPIED = (
    "workspace_id",
    "brand_id",
    "type",
    "source",
    "name",
    "origin_url",
    "created_by",
    "rights_confirmed_at",
    "rights_confirmed_by",
    "prompt_used",
    "provider",
    "model",
    "seed",
    "alt_text",
)


@dataclass(frozen=True)
class AssetView:
    asset: Asset
    derived: list[Asset]  # non-deleted renditions in asset_media.VARIANTS order


async def upload(
    db: AsyncSession,
    storage: Storage,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    user_id: uuid.UUID,
    data: bytes,
    filename: str,
    *,
    logo: bool,
) -> AssetView:
    name = asset_media.clean_name(filename)
    return await _create(db, storage, workspace_id, brand_id, user_id, data, name, logo=logo)


async def import_crawled(
    db: AsyncSession,
    storage: Storage,
    http: SafeHttpClient,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    user_id: uuid.UUID,
    url: str,
    *,
    rights_confirmed: bool,
    logo: bool,
) -> AssetView:
    """FR-C2: a crawled image becomes an asset only once the user confirms the rights."""
    if not rights_confirmed:
        raise AppError(
            "rights_not_confirmed", 422, "Confirm you have the rights to use this image."
        )
    user_agent = f"AutoMarketerBot/1.0 (+{get_settings().public_api_url})"
    response = await http.get(
        url, headers={"User-Agent": user_agent}, max_bytes=asset_media.MAX_IMAGE_BYTES
    )
    if not 200 <= response.status < 300:
        raise AppError("image_unavailable", 422, "We couldn't fetch this image.")
    if asset_media.sniff(response.content)[0] != "image":
        raise asset_media.unsupported()
    name = asset_media.clean_name(unquote(urlsplit(url).path.rsplit("/", 1)[-1]))
    return await _create(
        db,
        storage,
        workspace_id,
        brand_id,
        user_id,
        response.content,
        name,
        logo=logo,
        origin_url=url,
    )


async def create_generated(
    db: AsyncSession,
    storage: Storage,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    data: bytes,
    *,
    name: str,
    prompt_used: str,
    provider: str,
    model: str,
    seed: int | None,
    alt_text: str = "",
) -> AssetView:
    """FR-E3: a generated image; every row of its set carries the prompt, provider, model, seed."""
    if asset_media.sniff(data)[0] != "image":
        raise asset_media.unsupported()
    provenance = {
        "prompt_used": prompt_used,
        "provider": provider,
        "model": model,
        "seed": seed,
        "alt_text": alt_text,
    }
    return await _create(
        db, storage, workspace_id, brand_id, None, data, name, logo=False, provenance=provenance
    )


async def create_version(
    db: AsyncSession,
    storage: Storage,
    base: Asset,
    data: bytes,
    *,
    user_id: uuid.UUID,
    prompt_used: str,
    provider: str,
    model: str,
) -> AssetView:
    """FR-C4: an AI edit of `base` as an asset of its own that names the photo the chain began
    with. It is a generated image, so posts label it as AI, with the base's origin and rights."""
    return await _create(
        db,
        storage,
        base.workspace_id,
        base.brand_id,
        user_id,
        data,
        base.name,
        logo=False,
        provenance={
            "prompt_used": prompt_used,
            "provider": provider,
            "model": model,
            "seed": None,
            "version_of": base.version_of or base.id,
            "tags": base.tags,
            "origin_url": base.origin_url,
            "rights_confirmed_at": base.rights_confirmed_at,
            "rights_confirmed_by": base.rights_confirmed_by,
        },
    )


async def create_rendered(
    db: AsyncSession,
    storage: Storage,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    video: RenderedVideo,
    *,
    name: str,
    source: str,
    script: VideoScript,
) -> Asset:
    """FR-F1: a slideshow the video_render job made, stored byte for byte as one original with the
    render marker; `prompt_used` holds its script."""
    if asset_media.sniff(video.data) != ("video", "mp4"):
        raise asset_media.unsupported()
    asset_media.check_size("video", len(video.data))
    row = Asset(
        workspace_id=workspace_id,
        brand_id=brand_id,
        variant="original",
        type="video",
        source=source,
        name=name,
        ext="mp4",
        size_bytes=len(video.data),
        width=video.width,
        height=video.height,
        created_by=None,
        rights_confirmed_at=datetime.now(UTC),
        tags=[],
        alt_text="",
        provider=RENDER_PROVIDER,
        model=RENDER_MODEL,
        prompt_used=script.model_dump_json(),
    )
    db.add(row)
    await db.flush()
    await _store(db, storage, [(asset_key(workspace_id, brand_id, row.id, "mp4"), video.data)])
    log.info("asset_created", asset_id=str(row.id), type="video", source=source)
    return row


async def create_overlaid(
    db: AsyncSession, storage: Storage, base: Asset, out: Overlaid
) -> Asset | None:
    """FR-E4: the overlay composite of `base` as its `overlay` child, with the base's provenance;
    None, and nothing stored, once the base is deleted. The share lock holds off a delete of the
    base until the child is committed, so the delete's child cascade marks it too."""
    live = await db.scalar(
        select(Asset.id)
        .where(Asset.id == base.id, Asset.deleted_at.is_(None))
        .with_for_update(read=True)
    )
    if live is None:
        return None
    row = Asset(
        parent_id=base.id,
        variant=OVERLAY,
        ext="jpg",
        size_bytes=len(out.data),
        width=out.width,
        height=out.height,
        colours=[],
        tags=[],
        **{name: getattr(base, name) for name in OVERLAY_COPIED},
    )
    db.add(row)
    await db.flush()
    await _store(
        db, storage, [(asset_key(row.workspace_id, row.brand_id, row.id, "jpg"), out.data)]
    )
    return row


def fit_variant(platform: str) -> str:
    return f"fit:{platform}"


async def create_fit(
    db: AsyncSession, storage: Storage, original: Asset, platform: str, out: Rendition
) -> None:
    """FR-H5: `out` as the original's rendition for one platform, with its provenance; nothing once
    the original is deleted or has one. The lock lets one caller store it and holds off a delete
    of the original until it is committed."""
    live = await db.scalar(
        select(Asset.id)
        .where(Asset.id == original.id, Asset.deleted_at.is_(None))
        .with_for_update(key_share=True)
    )
    made = await db.scalar(
        select(Asset.id)
        .where(Asset.parent_id == original.id, Asset.variant == fit_variant(platform))
        .where(Asset.deleted_at.is_(None))
        .limit(1)
    )
    if live is None or made is not None:
        return
    row = Asset(
        parent_id=original.id,
        variant=fit_variant(platform),
        ext=out.ext,
        size_bytes=len(out.data),
        width=out.width,
        height=out.height,
        colours=[],
        tags=[],
        **{name: getattr(original, name) for name in OVERLAY_COPIED},
    )
    db.add(row)
    await db.flush()
    key = asset_key(row.workspace_id, row.brand_id, row.id, row.ext)
    await _store(db, storage, [(key, out.data)])


def alt_text_ok(value: str) -> bool:
    """Whether a post can take it."""
    return bool(value.strip()) and len(value) <= ALT_MAX and not CONTROL.search(value)


def is_rendered(asset: Asset) -> bool:
    return (
        asset.type == "video"
        and asset.provider == RENDER_PROVIDER
        and asset.model == RENDER_MODEL
        and asset.created_by is None
    )


def scene_ids(asset: Asset) -> list[uuid.UUID]:
    """A rendered video's photo ids, each once, in scene order; [] for any other asset."""
    script = script_of(asset)
    return list(dict.fromkeys(s.asset_id for s in script.scenes)) if script is not None else []


def script_of(asset: Asset) -> VideoScript | None:
    """What a rendered video shows; None for any other asset."""
    if not is_rendered(asset) or asset.prompt_used is None:
        return None
    made = json.loads(asset.prompt_used)
    if isinstance(made, list):  # a video from before scripts: only its photo ids
        return VideoScript(
            template=DEFAULT, scenes=[VideoScene(asset_id=uuid.UUID(i)) for i in made]
        )
    return VideoScript.model_validate(made)


async def upload_from_owner(
    db: AsyncSession,
    storage: Storage,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    data: bytes,
    filename: str,
) -> AssetView:
    """FR-N1: a photo the owner sent through a photo request; sending it implies the rights."""
    if asset_media.sniff(data)[0] != "image":
        raise asset_media.unsupported()
    name = asset_media.clean_name(filename)
    return await _create(
        db, storage, workspace_id, brand_id, None, data, name, logo=False, owner=True
    )


async def _create(
    db: AsyncSession,
    storage: Storage,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    user_id: uuid.UUID | None,
    data: bytes,
    name: str,
    *,
    logo: bool,
    origin_url: str | None = None,
    provenance: dict[str, Any] | None = None,
    owner: bool = False,
) -> AssetView:
    kind, ext = asset_media.sniff(data)
    asset_media.check_size(kind, len(data))
    if logo and kind != "image":
        raise AppError("not_an_image", 422, "A logo must be an image.")
    focal: tuple[float, float] | None = None
    colours: list[str] = []
    if kind == "image":
        images = await asyncio.to_thread(asset_media.process_image, data, ext, logo=logo)
        renditions, focal, colours = images.renditions, images.focal, images.colours
    else:
        renditions = [Rendition("original", data, ext, None, None)]  # stored byte-for-byte
    crawled = origin_url is not None
    now = datetime.now(UTC)
    common: dict[str, Any] = {
        "workspace_id": workspace_id,
        "brand_id": brand_id,
        "type": "logo" if logo else kind,
        "source": (
            "owner"
            if owner
            else "crawled"
            if crawled
            else "generated"
            if provenance
            else "uploaded"
        ),
        "name": name,
        "origin_url": origin_url,
        "created_by": user_id,
        "rights_confirmed_at": now if crawled or owner else None,
        "rights_confirmed_by": user_id if crawled else None,
        "tags": [],
        "alt_text": "",
        **(provenance or {}),
    }
    rows: list[Asset] = []
    for r in renditions:
        row = Asset(
            parent_id=rows[0].id if rows else None,
            variant=r.variant,
            ext=r.ext,
            size_bytes=len(r.data),
            width=r.width,
            height=r.height,
            colours=colours if not rows else [],
            focal_x=focal[0] if focal and not rows else None,
            focal_y=focal[1] if focal and not rows else None,
            **common,
        )
        db.add(row)
        await db.flush()  # the id the next child points at
        rows.append(row)
    if common["type"] == "image" and not common["alt_text"]:  # FR-C3
        await JobQueue.enqueue(
            db,
            workspace_id=workspace_id,
            type="asset_alt_text",
            payload={"asset_id": str(rows[0].id)},
            max_attempts=3,
        )
    objects = [
        (asset_key(workspace_id, brand_id, row.id, row.ext), r.data)
        for row, r in zip(rows, renditions, strict=True)
    ]
    await _store(db, storage, objects)
    original = rows[0]
    log.info(
        "asset_created",
        asset_id=str(original.id),
        type=original.type,
        source=original.source,
        size_bytes=original.size_bytes,
    )
    return AssetView(original, rows[1:])


async def _store(db: AsyncSession, storage: Storage, objects: list[tuple[str, bytes]]) -> None:
    """Puts the bytes, then commits; on any failure deletes the keys it wrote."""
    written: list[str] = []
    try:
        for key, data in objects:
            await storage.put(key, data)
            written.append(key)
        await db.commit()
    except BaseException:
        for key in written:
            with contextlib.suppress(Exception):
                await storage.delete(key)
        raise


async def list_for_brand(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    cursor: uuid.UUID | None,
    limit: int,
) -> tuple[list[AssetView], uuid.UUID | None]:
    """Non-deleted originals, newest first; the cursor is the last item's id."""
    query = select(Asset).where(
        Asset.workspace_id == workspace_id,
        Asset.brand_id == brand_id,
        Asset.parent_id.is_(None),
        Asset.deleted_at.is_(None),
    )
    if cursor is not None:
        query = query.where(Asset.id < cursor)
    found = list(await db.scalars(query.order_by(Asset.id.desc()).limit(limit + 1)))
    page = found[:limit]
    next_cursor = page[-1].id if len(found) > limit else None
    return await _views(db, page), next_cursor


async def get(db: AsyncSession, asset_id: uuid.UUID, workspace_id: uuid.UUID) -> AssetView:
    return (await _views(db, [await _load(db, asset_id, workspace_id)]))[0]


async def edit(
    db: AsyncSession,
    asset_id: uuid.UUID,
    workspace_id: uuid.UUID,
    *,
    tags: list[str] | None,
    alt_text: str | None,
) -> AssetView:
    asset = await _load(db, asset_id, workspace_id)
    if tags is not None:
        asset.tags = list(dict.fromkeys(tags))
    if alt_text is not None:
        asset.alt_text = alt_text
    await db.commit()
    await db.refresh(asset)  # updated_at is set by the database
    return (await _views(db, [asset]))[0]


async def delete(db: AsyncSession, asset_id: uuid.UUID, workspace_id: uuid.UUID) -> None:
    """Soft delete (FR-C4): the asset and its live children share one timestamp; bytes stay."""
    await soft_delete(db, await _load(db, asset_id, workspace_id))
    await db.commit()


async def soft_delete(db: AsyncSession, asset: Asset) -> None:
    """Marks the asset, its live children (flagged deleted_with_parent) and the live rendered videos
    made from it deleted with one timestamp, in the caller's transaction."""
    now = datetime.now(UTC)
    # Always written: clears a flag a parent's delete set after this row was loaded.
    await db.execute(
        update(Asset).where(Asset.id == asset.id).values(deleted_at=now, deleted_with_parent=False)
    )
    await db.execute(
        update(Asset)
        .where(Asset.parent_id == asset.id, Asset.deleted_at.is_(None))
        .values(deleted_at=now, deleted_with_parent=True)
    )
    if asset.type == "image":
        # A rendered video shows its scene photos, so it goes with them (a restore leaves it).
        await db.execute(
            update(Asset)
            .where(
                Asset.workspace_id == asset.workspace_id,
                Asset.brand_id == asset.brand_id,
                Asset.type == "video",
                Asset.provider == RENDER_PROVIDER,
                Asset.model == RENDER_MODEL,
                Asset.created_by.is_(None),
                Asset.deleted_at.is_(None),
                func.strpos(Asset.prompt_used, f'"{asset.id}"') > 0,
            )
            .values(deleted_at=now)
        )


async def restore(db: AsyncSession, asset_id: uuid.UUID, workspace_id: uuid.UUID) -> AssetView:
    """Undoes one delete within 30 days: children deleted on their own stay deleted."""
    asset = await _load(db, asset_id, workspace_id, deleted=True)
    if asset.deleted_at is not None:
        if asset.deleted_at < datetime.now(UTC) - RESTORE_WINDOW:
            raise not_found()
        await db.execute(
            update(Asset)
            .where(Asset.parent_id == asset.id, Asset.deleted_with_parent)
            .values(deleted_at=None, deleted_with_parent=False)
        )
        asset.deleted_at = None
        asset.deleted_with_parent = False
        await db.commit()
        await db.refresh(asset)
    return (await _views(db, [asset]))[0]


async def signed_url(
    db: AsyncSession, storage: Storage, asset_id: uuid.UUID, workspace_id: uuid.UUID
) -> tuple[str, datetime]:
    """FR-C5: a URL valid for 15 minutes, and when it expires."""
    asset = await _load(db, asset_id, workspace_id)
    expires_at = datetime.now(UTC) + timedelta(seconds=URL_EXPIRES_IN)
    key = asset_key(workspace_id, asset.brand_id, asset.id, asset.ext)
    return await storage.signed_url(key, URL_EXPIRES_IN), expires_at


async def _load(
    db: AsyncSession, asset_id: uuid.UUID, workspace_id: uuid.UUID, *, deleted: bool = False
) -> Asset:
    query = select(Asset).where(Asset.id == asset_id, Asset.workspace_id == workspace_id)
    if not deleted:
        query = query.where(Asset.deleted_at.is_(None))
    # populate_existing: a bulk UPDATE may have changed rows this session already holds.
    asset = await db.scalar(query.execution_options(populate_existing=True))
    if asset is None:
        raise not_found()
    return asset


async def _views(db: AsyncSession, assets: list[Asset]) -> list[AssetView]:
    children = await db.scalars(
        select(Asset)
        .where(
            Asset.parent_id.in_([a.id for a in assets]),
            Asset.deleted_at.is_(None),
            Asset.variant.in_(asset_media.VARIANTS),  # not a post's composite or a platform's fit
        )
        .execution_options(populate_existing=True)
    )
    by_parent: dict[uuid.UUID, list[Asset]] = {a.id: [] for a in assets}
    for child in sorted(children, key=lambda c: asset_media.VARIANTS.index(c.variant)):
        assert child.parent_id is not None
        by_parent[child.parent_id].append(child)
    return [AssetView(a, by_parent[a.id]) for a in assets]


def not_found() -> AppError:
    return AppError("asset_not_found", 404, "Asset not found")
