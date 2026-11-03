"""LocalDiskStorage for dev and tests. Its signed URLs are served by GET /v1/storage/{key}."""

import asyncio
import hashlib
import hmac
import os
import secrets
import tempfile
import time
from pathlib import Path

from app.providers.storage.base import InvalidKey, ObjectNotFound, Storage, check_expires_in
from app.providers.storage.keys import validate_key

# shortcut: per-process key, URLs signed by another process (worker, reloaded API) fail; set STORAGE_SIGNING_KEY when that matters  # noqa: E501
_PROCESS_KEY = secrets.token_bytes(32)


class LocalDiskStorage(Storage):
    def __init__(
        self,
        root: Path,
        signing_key: bytes | None = None,
        public_api_url: str = "http://localhost:5110",
    ) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.root = root.resolve()
        self._signing_key = signing_key or _PROCESS_KEY
        self._public_api_url = public_api_url

    def _path(self, key: str) -> Path:
        path = (self.root / validate_key(key)).resolve()
        if not path.is_relative_to(self.root):
            raise InvalidKey("invalid storage key")
        return path

    async def put(self, key: str, data: bytes) -> None:
        await asyncio.to_thread(_write_atomic, self._path(key), data)

    async def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError:
            raise ObjectNotFound(key) from None

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, missing_ok=True)

    async def signed_url(self, key: str, expires_in: int = 900) -> str:
        validate_key(key)
        check_expires_in(expires_in)
        expires = int(time.time()) + expires_in
        sig = self._sign(key, expires)
        return f"{self._public_api_url}/v1/storage/{key}?expires={expires}&sig={sig}"

    def verify(self, key: str, expires: int, sig: str) -> bool:
        if expires < time.time():
            return False
        # Bytes: compare_digest raises TypeError on non-ASCII str, and sig is untrusted input.
        return hmac.compare_digest(self._sign(key, expires).encode(), sig.encode())

    def _sign(self, key: str, expires: int) -> str:
        message = f"{key}\n{expires}".encode()
        return hmac.new(self._signing_key, message, hashlib.sha256).hexdigest()

    async def check(self) -> None:
        await asyncio.to_thread(_probe_writable, self.root)


def _write_atomic(path: Path, data: bytes) -> None:
    """Temp file in the same directory, then os.replace: a crash never leaves a partial object."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _probe_writable(root: Path) -> None:
    with tempfile.TemporaryFile(dir=root):
        pass
