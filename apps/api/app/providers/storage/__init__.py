"""Object storage (FR-C5, NFR-P4). build_storage picks the backend from Settings."""

from app.core.settings import Settings
from app.providers.storage.base import Storage
from app.providers.storage.local import LocalDiskStorage
from app.providers.storage.s3 import S3Storage


def build_storage(settings: Settings) -> Storage:
    if settings.storage_backend == "s3":
        return S3Storage(settings.s3_bucket, settings.s3_endpoint_url, settings.s3_region)
    key = settings.storage_signing_key
    return LocalDiskStorage(
        settings.storage_local_root,
        signing_key=key.get_secret_value().encode() if key else None,
        public_api_url=settings.public_api_url,
    )
