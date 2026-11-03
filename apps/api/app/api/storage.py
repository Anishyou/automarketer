"""GET /v1/storage/{key} serves local signed URLs (FR-C5); included only for the local backend."""

from fastapi import APIRouter, Request, Response

from app.services import storage

router = APIRouter()


@router.get("/v1/storage/{key:path}", response_class=Response)
async def download(request: Request, key: str, expires: int, sig: str) -> Response:
    data, content_type = await storage.read_signed(request.app.state.storage, key, expires, sig)
    return Response(content=data, media_type=content_type)
