from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from moto import mock_aws

from app.core.settings import Settings
from tests.helpers import BAD_KEYS, VALID_KEY, storage_mod

BUCKET = "test-bucket"


@pytest.fixture
def s3_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Fake AWS env, moto active, and the bucket created (S3Storage never creates buckets)."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


@pytest.fixture
def storage(s3_client: Any) -> Any:
    built = storage_mod("").build_storage(
        Settings(_env_file=None, storage_backend="s3", s3_bucket=BUCKET)
    )
    assert isinstance(built, storage_mod("s3").S3Storage)
    return built


def object_count(client: Any) -> int:
    return int(client.list_objects_v2(Bucket=BUCKET).get("KeyCount", 0))


class TestNFR_S2:
    @pytest.mark.parametrize("method", ["put", "get", "delete", "signed_url"])
    @pytest.mark.parametrize("key", BAD_KEYS.values(), ids=BAD_KEYS.keys())
    async def test_nfr_s2_4_bad_key_raises_and_bucket_stays_empty(
        self, storage: Any, s3_client: Any, method: str, key: str
    ) -> None:
        args = (key, b"x") if method == "put" else (key,)
        with pytest.raises(storage_mod("base").InvalidKey):
            await getattr(storage, method)(*args)
        assert object_count(s3_client) == 0


class TestNFR_P4:
    async def test_nfr_p4_6_round_trip_and_content_type(self, storage: Any, s3_client: Any) -> None:
        await storage.put(VALID_KEY, b"abc")
        assert await storage.get(VALID_KEY) == b"abc"
        assert s3_client.head_object(Bucket=BUCKET, Key=VALID_KEY)["ContentType"] == "image/jpeg"
        await storage.put(VALID_KEY, b"second")
        assert await storage.get(VALID_KEY) == b"second"
        await storage.delete(VALID_KEY)
        with pytest.raises(storage_mod("base").ObjectNotFound):
            await storage.get(VALID_KEY)
        await storage.delete(VALID_KEY)
        assert object_count(s3_client) == 0

    async def test_nfr_p4_6_check_passes_when_the_bucket_exists(self, storage: Any) -> None:
        await storage.check()

    async def test_nfr_p4_6_check_fails_when_the_bucket_is_missing(self, s3_client: Any) -> None:
        missing = storage_mod("").build_storage(
            Settings(_env_file=None, storage_backend="s3", s3_bucket="no-such-bucket")
        )
        with pytest.raises(Exception):  # noqa: B017, PT011 - any failure type is acceptable
            await missing.check()
        # S3Storage never creates buckets.
        names = [b["Name"] for b in s3_client.list_buckets()["Buckets"]]
        assert names == [BUCKET]


class TestFR_C5:
    async def test_fr_c5_7_signed_url_carries_bucket_key_expiry_and_signature(
        self, storage: Any
    ) -> None:
        url = await storage.signed_url(VALID_KEY, expires_in=600)
        parts = urlsplit(url)
        assert BUCKET in parts.netloc + parts.path
        assert VALID_KEY in parts.path
        query = parse_qs(parts.query)
        assert query["X-Amz-Expires"] == ["600"]
        assert "X-Amz-Signature" in query

    @pytest.mark.parametrize("expires_in", [0, -1, 604801])
    async def test_fr_c5_8_s3_rejects_out_of_range_expiry(
        self, storage: Any, expires_in: int
    ) -> None:
        with pytest.raises(ValueError, match=r"."):
            await storage.signed_url(VALID_KEY, expires_in=expires_in)

    @pytest.mark.parametrize("expires_in", [1, 604800])
    async def test_fr_c5_8_s3_accepts_the_bounds(self, storage: Any, expires_in: int) -> None:
        url = await storage.signed_url(VALID_KEY, expires_in=expires_in)
        assert f"X-Amz-Expires={expires_in}" in url
