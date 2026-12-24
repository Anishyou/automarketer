"""GET /v1/storage/{key} serves local signed URLs (FR-C5); included only for the local backend."""

import re

from fastapi import APIRouter, Request, Response

from app.core.errors import AppError
from app.services import storage

router = APIRouter()

# One byte range (Safari plays a <video> only from 206 answers); anything else gets the whole body.
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")


@router.get("/v1/storage/{key:path}", response_class=Response)
async def download(request: Request, key: str, expires: int, sig: str) -> Response:
    # shortcut: reads the whole object to answer a range; stream from disk if videos grow large.
    data, content_type = await storage.read_signed(request.app.state.storage, key, expires, sig)
    headers = {"Accept-Ranges": "bytes"}
    size = len(data)
    match = _RANGE.fullmatch(request.headers.get("range", "").strip())
    first, last = match.groups() if match else ("", "")
    # A missing, multi-part or invalid range (last before first) is ignored (RFC 9110 14.2).
    if (not first and not last) or (first and last and int(last) < int(first)):
        return Response(content=data, media_type=content_type, headers=headers)
    if first:
        start, end = int(first), min(int(last), size - 1) if last else size - 1
    else:
        start, end = max(size - int(last), 0), size - 1
    if start >= size or end < start:
        raise AppError(
            "range_not_satisfiable",
            416,
            "The requested range is outside the file.",
            headers={"Content-Range": f"bytes */{size}"},
        )
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return Response(
        content=data[start : end + 1], status_code=206, media_type=content_type, headers=headers
    )
