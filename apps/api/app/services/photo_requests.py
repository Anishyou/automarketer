"""Photo requests (FR-N1): a link the owner opens to send photos, optionally behind a PIN.

The token is returned once, by create, and lives only in the URL and the email; the row keeps its
sha256. Every public check runs under a row lock, so the 30-file cap and the PIN counter hold
under concurrent requests."""

import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Update

from app.core.errors import AppError
from app.core.security import hash_token, new_session_token
from app.core.settings import get_settings
from app.domain.accounts import User, Workspace, not_deleting
from app.domain.brands import Brand
from app.domain.jobs import Job, JobStatus
from app.domain.photo_requests import PhotoRequest
from app.providers.email.base import Email, EmailError, EmailProvider
from app.providers.messenger.base import Message, Messenger
from app.providers.storage.base import Storage
from app.services import assets, whatsapp
from app.services.assets import AssetView
from app.workers.queue import JobQueue

log = structlog.get_logger()

LIFETIME = timedelta(days=7)
SETTLE = timedelta(minutes=10)  # the upload is over when no file came for this long
MAX_FILES = 30
MAX_PIN_FAILURES = 10
MAX_TOKEN_LENGTH = 128

# Icons are keys of the web's shotIcons (apps/web/components/brand/types.ts).
SHOT_LISTS: dict[str, list[dict[str, str]]] = {
    "restaurant": [
        {"text": "3 dishes you're proud of", "icon": "dish"},
        {"text": "The room, with the lights on", "icon": "room"},
        {"text": "Your team at work", "icon": "team"},
        {"text": "The entrance from the street", "icon": "door"},
    ],
    "nightlife": [
        {"text": "The room when it's full", "icon": "room"},
        {"text": "The bar", "icon": "bar"},
        {"text": "The DJ or stage", "icon": "camera"},
        {"text": "Your door team", "icon": "team"},
    ],
    "salon": [
        {"text": "A finished look or two", "icon": "camera"},
        {"text": "Your chairs and mirrors", "icon": "chair"},
        {"text": "The team", "icon": "team"},
        {"text": "The shop front", "icon": "door"},
    ],
}
DEFAULT_SHOTS = [
    {"text": "A few photos of what you sell", "icon": "camera"},
    {"text": "Inside, with the lights on", "icon": "room"},
    {"text": "Your team at work", "icon": "team"},
    {"text": "The front door or shop front", "icon": "door"},
]


def shots_for(vertical: str | None) -> list[dict[str, str]]:
    return SHOT_LISTS.get(vertical or "", DEFAULT_SHOTS)


async def create(
    db: AsyncSession,
    email_provider: EmailProvider,
    messenger: Messenger | None,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    email: str | None,
    phone: str | None,
    brand_name: str,
    vertical: str | None,
    pin: bool,
) -> tuple[PhotoRequest, str]:
    """The request and its URL, sent to the email or, on WhatsApp, to the phone. It goes out
    before the commit: a failed send leaves nothing behind, and the token never has to be stored
    to send it later."""
    if phone is not None:
        messenger = whatsapp.available(messenger)
        key = f"photo_requests:{workspace_id}"
        await whatsapp.charge(db, phone, key, whatsapp.REQUESTS_PER_DAY)
    workspace = await db.get(Workspace, workspace_id)
    user = await db.get(User, user_id)
    assert workspace is not None and user is not None  # authorize() found both
    token = new_session_token()
    request = PhotoRequest(
        workspace_id=workspace_id,
        brand_id=brand_id,
        created_by=user_id,
        email=email,
        phone=phone,
        brand_name=brand_name,
        vertical=vertical,
        sender_name=workspace.name,
        sender_email=user.email,
        token_hash=hash_token(token),
        pin=f"{secrets.randbelow(10000):04d}" if pin else None,
        expires_at=datetime.now(UTC) + LIFETIME,
    )
    url = f"{get_settings().public_web_url}/p/{token}"
    until = request.expires_at
    if phone is not None:
        assert messenger is not None
        params = (request.sender_name, brand_name, f"{until.day} {until:%b}")
        await whatsapp.deliver(
            messenger,
            Message(to=phone, template="photo_request", params=params, links=(token,)),
        )
    text = (
        f"{request.sender_name} is setting up {brand_name}'s posts and would love a few real"
        f" photos.\n\nPick them from your phone here: {url}\n\n"
        f"This link works until {until.day} {until:%b}.\n"
    )
    if email is not None:
        try:
            await email_provider.send(
                Email(to=email, subject=f"Send photos to {brand_name}", text=text)
            )
        except EmailError:
            raise AppError("email_failed", 502, "We couldn't send the email. Try again.") from None
    # A held brand now waits for this request, unless the owner has already answered one.
    answered = exists().where(PhotoRequest.brand_id == brand_id, PhotoRequest.files_received > 0)
    await db.execute(
        _held(workspace_id, brand_id).where(~answered).values(drafts_held_until=request.expires_at)
    )
    db.add(request)
    await db.commit()
    log.info("photo_request_created", photo_request_id=str(request.id))
    return request, url


async def skip(db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> None:
    """The owner won't be asked: the brand's drafts no longer wait."""
    found = await db.scalar(
        update(Brand)
        .where(Brand.id == brand_id, Brand.workspace_id == workspace_id)
        .values(drafts_held_until=None)
        .returning(Brand.id)
    )
    if found is None:  # deleted after authorize
        raise AppError("brand_not_found", 404, "Brand not found")
    await db.commit()
    log.info("photo_request_skipped", brand_id=str(brand_id))


async def read(db: AsyncSession, token: str) -> PhotoRequest:
    return await _open(db, token, lock=False)


async def check_pin(db: AsyncSession, token: str, pin: str | None) -> None:
    await _check_pin(db, await _open(db, token, lock=True), pin)


async def receive_file(
    db: AsyncSession, storage: Storage, token: str, data: bytes, filename: str, pin: str | None
) -> AssetView:
    request = await _open(db, token, lock=True)
    await _check_pin(db, request, pin)
    # Both are committed, or rolled back, with the asset.
    await db.execute(
        _held(request.workspace_id, request.brand_id).values(drafts_held_until=func.now() + SETTLE)
    )
    await _enqueue_repick(db, request.workspace_id, request.brand_id)
    request.files_received += 1  # committed by the asset's own commit, under the same lock
    try:
        view = await assets.upload_from_owner(
            db, storage, request.workspace_id, request.brand_id, data, filename
        )
    except Exception:
        await db.rollback()  # a failed upload does not count
        raise
    log.info(
        "photo_request_file_received",
        photo_request_id=str(request.id),
        asset_id=str(view.asset.id),
    )
    return view


def _held(workspace_id: uuid.UUID, brand_id: uuid.UUID) -> Update:
    """An UPDATE of the brand that only a brand still held takes: a lapsed or skipped hold never
    comes back."""
    return update(Brand).where(
        Brand.id == brand_id,
        Brand.workspace_id == workspace_id,
        Brand.drafts_held_until > func.now(),
    )


async def _enqueue_repick(db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> None:
    """One waiting photo_repick job per brand, SETTLE after the file that queued it."""
    pending = await db.scalar(
        select(Job.id)
        .where(
            Job.workspace_id == workspace_id,
            Job.type == "photo_repick",
            Job.status == JobStatus.queued,
            Job.cancel_requested.is_(False),
            Job.payload["brand_id"].astext == str(brand_id),
        )
        .limit(1)
        .with_for_update()  # no worker claims it before this file's commit
    )
    if pending is None:
        await JobQueue.enqueue(
            db,
            workspace_id=workspace_id,
            type="photo_repick",
            payload={"brand_id": str(brand_id)},
            run_after=datetime.now(UTC) + SETTLE,
            max_attempts=3,
        )


async def _open(db: AsyncSession, token: str, *, lock: bool) -> PhotoRequest:
    """The usable request for the token, else 404 or 410 (with what the expired page shows)."""
    request = None
    if len(token) <= MAX_TOKEN_LENGTH:
        query = select(PhotoRequest).where(
            PhotoRequest.token_hash == hash_token(token), not_deleting(PhotoRequest.workspace_id)
        )
        if lock:
            query = query.with_for_update()
        request = await db.scalar(query.execution_options(populate_existing=True))
    if request is None:
        raise AppError("photo_request_not_found", 404, "This link doesn't work.")
    details = {
        "brand_name": request.brand_name,
        "sender_name": request.sender_name,
        "sender_email": request.sender_email,
    }
    if datetime.now(UTC) >= request.expires_at:
        raise AppError("photo_request_expired", 410, "This link has expired.", details)
    if request.files_received >= MAX_FILES or request.pin_failures >= MAX_PIN_FAILURES:
        raise AppError("photo_request_used_up", 410, "This link has been used up.", details)
    return request


async def _check_pin(db: AsyncSession, request: PhotoRequest, given: str | None) -> None:
    if request.pin is None:
        return
    if given is not None and hmac.compare_digest(given.encode(), request.pin.encode()):
        return
    request.pin_failures += 1
    await db.commit()
    raise AppError("wrong_pin", 422, "That PIN isn't right.")
