"""S3Storage for production, any S3-compatible service. It never creates buckets."""

import asyncio
from functools import cached_property
from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.providers.storage.base import ObjectNotFound, Storage, check_expires_in
from app.providers.storage.keys import content_type_for, validate_key

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


class S3Storage(Storage):
    def __init__(self, bucket: str, endpoint_url: str | None, region: str) -> None:
        self.bucket = bucket
        self._endpoint_url = endpoint_url
        self._region = region

    @cached_property
    def _client(self) -> "S3Client":
        # Built on first use, inside a worker thread: boto3.client resolves credentials from the
        # default chain (AWS_* env, then instance metadata over the network) as it is created.
        return boto3.client(
            "s3",
            endpoint_url=self._endpoint_url,
            region_name=self._region,
            # Short connect timeout and few retries: a /ready check that gives up after 2 s must not
            # leave threads stuck on an unreachable endpoint. Reads keep the default for big media.
            config=Config(
                signature_version="s3v4",
                connect_timeout=2,
                retries={"mode": "standard", "max_attempts": 2},
            ),
        )

    async def put(self, key: str, data: bytes) -> None:
        content_type = content_type_for(key)
        await asyncio.to_thread(
            lambda: self._client.put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
            )
        )

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get, validate_key(key))

    def _get(self, key: str) -> bytes:
        try:
            response = self._client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") not in ("NoSuchKey", "404"):
                raise
            raise ObjectNotFound(key) from None
        return response["Body"].read()

    async def delete(self, key: str) -> None:
        validate_key(key)
        await asyncio.to_thread(lambda: self._client.delete_object(Bucket=self.bucket, Key=key))

    async def signed_url(self, key: str, expires_in: int = 900) -> str:
        validate_key(key)
        check_expires_in(expires_in)
        return await asyncio.to_thread(
            lambda: self._client.generate_presigned_url(
                "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires_in
            )
        )

    async def check(self) -> None:
        await asyncio.to_thread(lambda: self._client.head_bucket(Bucket=self.bucket))
