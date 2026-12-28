import dataclasses
import hashlib
import importlib
import inspect
import io
import json
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.core.settings import Settings
from tests.helpers import ASSET_ID, BRAND_ID, WS_ID, real_settings, storage_mod

VARIANT_ID = uuid.UUID("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5e")
PLATFORMS = {"instagram", "facebook", "gbp", "linkedin"}
CAPTION = "Crème brûlée 🍮\n\n#dessert #paris"
WHEN = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)


def pub(name: str = "") -> Any:
    """app.providers.publishers[.<name>], imported at call time (not built yet)."""
    return importlib.import_module("app.providers.publishers" + (f".{name}" if name else ""))


def media(ext: str = "jpg") -> Any:
    key = storage_mod("keys").asset_key(WS_ID, BRAND_ID, ASSET_ID, ext)
    return pub("base").Media(key, storage_mod("keys").CONTENT_TYPES[ext], ext)


def spec(**changes: Any) -> Any:
    values: dict[str, Any] = {
        "workspace_id": WS_ID,
        "brand_id": BRAND_ID,
        "post_id": uuid.UUID("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5f"),
        "post_variant_id": VARIANT_ID,
        "platform": "instagram",
        "caption": CAPTION,
        "first_comment": "Recette en commentaire",
        "link": "https://nori.example/menu",
        "alt_text": "Une crème brûlée",
        "ai_generated": False,
        "scheduled_for": WHEN,
        "media": None,
    }
    return pub("base").PostSpec(**(values | changes))


def storage(tmp_path: Path) -> Any:
    return storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)


def export_key() -> str:
    key: str = storage_mod("keys").export_key(WS_ID, BRAND_ID, VARIANT_ID)
    return key


async def published_zip(store: Any, s: Any) -> zipfile.ZipFile:
    result = await pub("export").ExportPublisher(store).publish(s, f"{VARIANT_ID}:1")
    assert result == pub("base").PublishResult(None, None, export_key())
    return zipfile.ZipFile(io.BytesIO(await store.get(export_key())))


class TestFR_H2:
    # AC 1: FakePublisher
    async def test_fr_h2_1_same_key_twice_publishes_once(self) -> None:
        fake = pub("fake").FakePublisher()
        first = await fake.publish(spec(), "k:1")
        second = await fake.publish(spec(), "k:1")
        assert first == second
        assert list(fake.published) == ["k:1"]
        assert fake.calls == [("instagram", "k:1"), ("instagram", "k:1")]

    async def test_fr_h2_1_remote_id_and_url_are_derived_from_the_key(self) -> None:
        fake = pub("fake").FakePublisher()
        result = await fake.publish(spec(platform="gbp"), "k:1")
        remote_id = "fake-" + hashlib.sha256(b"k:1").hexdigest()[:16]
        assert result.remote_id == remote_id
        assert result.url == f"https://fake-publisher.invalid/gbp/{remote_id}"
        assert result.export_key is None

    async def test_fr_h2_1_fail_after_records_the_publish_then_raises(self) -> None:
        fake = pub("fake").FakePublisher(fail_after=[RuntimeError()])
        with pytest.raises(RuntimeError):
            await fake.publish(spec(), "k:1")
        assert len(fake.published) == 1
        stored_spec, stored = fake.published["k:1"]
        assert stored_spec == spec()
        again = await fake.publish(spec(), "k:1")
        assert again.remote_id == stored.remote_id
        assert len(fake.published) == 1
        assert len(fake.calls) == 2

    async def test_fr_h2_1_fail_before_records_nothing(self) -> None:
        fake = pub("fake").FakePublisher(fail_before=[RuntimeError()])
        with pytest.raises(RuntimeError):
            await fake.publish(spec(), "k:1")
        assert fake.published == {}
        assert fake.calls == [("instagram", "k:1")]

    async def test_fr_h2_1_fetch_metrics_is_fixed(self) -> None:
        fake = pub("fake").FakePublisher()
        got = await fake.fetch_metrics(
            "fake-x", brand_id=BRAND_ID, platform="instagram", aggregator_profile_key=None
        )
        assert got == pub("base").PostMetrics(100, 80, 10, 2, 1, 1, 5)

    async def test_fr_h2_1_flags_and_issues(self) -> None:
        base = pub("base")
        fake = pub("fake").FakePublisher(issues=["a", "b"])
        assert isinstance(fake, base.Publisher)
        assert fake.publishes_ahead is False
        assert fake.supports_idempotency is True
        assert pub("fake").FakePublisher(idempotent=False).supports_idempotency is False
        assert await fake.validate(spec()) == ["a", "b"]
        assert await pub("fake").FakePublisher().validate(spec()) == []

    # AC 2: ExportPublisher ZIP
    @pytest.mark.parametrize("ext", ["jpg", "mp4"])
    async def test_fr_h2_2_members_with_media(self, tmp_path: Path, ext: str) -> None:
        store = storage(tmp_path)
        await store.put(media(ext).key, b"media-bytes")
        zf = await published_zip(store, spec(media=media(ext)))
        assert zf.namelist() == ["caption.txt", "post.json", f"media.{ext}"]
        assert zf.read(f"media.{ext}") == b"media-bytes"

    async def test_fr_h2_2_members_without_media(self, tmp_path: Path) -> None:
        zf = await published_zip(storage(tmp_path), spec())
        assert zf.namelist() == ["caption.txt", "post.json"]

    async def test_fr_h2_2_caption_is_utf8_without_bom(self, tmp_path: Path) -> None:
        zf = await published_zip(storage(tmp_path), spec())
        raw = zf.read("caption.txt")
        assert raw == CAPTION.encode("utf-8")
        assert not raw.startswith(b"\xef\xbb\xbf")

    async def test_fr_h2_2_post_json_has_exactly_the_keys(self, tmp_path: Path) -> None:
        zf = await published_zip(storage(tmp_path), spec())
        raw = zf.read("post.json")
        assert "Une crème brûlée".encode() in raw  # ensure_ascii=False
        assert json.loads(raw.decode("utf-8")) == {
            "platform": "instagram",
            "publish_at": "2026-11-20T10:00:00Z",
            "first_comment": "Recette en commentaire",
            "link": "https://nori.example/menu",
            "alt_text": "Une crème brûlée",
            "ai_generated": False,
        }

    async def test_fr_h2_2_compression_and_fixed_dates(self, tmp_path: Path) -> None:
        store = storage(tmp_path)
        await store.put(media().key, b"jpeg")
        zf = await published_zip(store, spec(media=media()))
        kinds = {i.filename: i.compress_type for i in zf.infolist()}
        assert kinds == {
            "caption.txt": zipfile.ZIP_DEFLATED,
            "post.json": zipfile.ZIP_DEFLATED,
            "media.jpg": zipfile.ZIP_STORED,
        }
        assert {i.date_time for i in zf.infolist()} == {(1980, 1, 1, 0, 0, 0)}

    async def test_fr_h2_2_publishing_again_gives_identical_bytes(self, tmp_path: Path) -> None:
        store = storage(tmp_path)
        await store.put(media().key, b"jpeg")
        publisher = pub("export").ExportPublisher(store)
        await publisher.publish(spec(media=media()), f"{VARIANT_ID}:1")
        first = await store.get(export_key())
        await publisher.publish(spec(media=media()), f"{VARIANT_ID}:2")
        assert await store.get(export_key()) == first
        assert storage_mod("keys").validate_key(export_key()) == export_key()

    async def test_fr_h2_2_flags_validate_and_metrics(self, tmp_path: Path) -> None:
        publisher = pub("export").ExportPublisher(storage(tmp_path))
        assert isinstance(publisher, pub("base").Publisher)
        assert publisher.supports_idempotency is True
        assert publisher.publishes_ahead is True
        assert await publisher.validate(spec()) == []
        got = await publisher.fetch_metrics(
            "x", brand_id=BRAND_ID, platform="instagram", aggregator_profile_key=None
        )
        assert got is None

    # AC 3: export errors
    async def test_fr_h2_3_missing_media_is_a_permanent_error(self, tmp_path: Path) -> None:
        publisher = pub("export").ExportPublisher(storage(tmp_path))
        with pytest.raises(pub("base").PublishError) as caught:
            await publisher.publish(spec(media=media()), f"{VARIANT_ID}:1")
        err = caught.value
        assert (err.code, err.message, err.retryable) == (
            "media_missing",
            "The post's image is missing from storage.",
            False,
        )

    # Review C2 (round 1): storage and connection errors are retryable, not propagated.
    async def test_fr_h2_3_media_read_errors_are_retryable(self, tmp_path: Path) -> None:
        boom = PermissionError("disk says no")

        class Broken:
            async def get(self, key: str) -> bytes:
                raise boom

            async def put(self, key: str, data: bytes) -> None:
                raise AssertionError("nothing is stored when the media can't be read")

        publisher = pub("export").ExportPublisher(Broken())
        with pytest.raises(pub("base").PublishError) as caught:
            await publisher.publish(spec(media=media()), f"{VARIANT_ID}:1")
        err = caught.value
        assert (err.code, err.message, err.retryable) == (
            "storage_unavailable",
            "The export storage is unavailable.",
            True,
        )
        assert err.__cause__ is boom

    async def test_fr_h2_3_store_errors_are_retryable(self, tmp_path: Path) -> None:
        boom = ConnectionError("endpoint unreachable")

        class Unreachable:
            async def put(self, key: str, data: bytes) -> None:
                raise boom

        publisher = pub("export").ExportPublisher(Unreachable())
        with pytest.raises(pub("base").PublishError) as caught:
            await publisher.publish(spec(), f"{VARIANT_ID}:1")
        assert (caught.value.code, caught.value.retryable) == ("storage_unavailable", True)
        assert caught.value.__cause__ is boom


class TestFR_H8:
    # AC 5: build_publishers (rewrites job 029's test_fr_h2_4_*: V0-30 is built)
    @pytest.mark.parametrize("mode", ["fake", "real"])
    def test_fr_h8_5_v0_platforms_share_one_aggregator_publisher(
        self, tmp_path: Path, mode: str
    ) -> None:
        settings = Settings(_env_file=None) if mode == "fake" else real_settings()
        routes = pub().build_publishers(settings, storage(tmp_path))
        assert set(routes) == PLATFORMS
        aggregator = routes["instagram"]
        assert isinstance(aggregator, pub("aggregator").AggregatorPublisher)
        assert routes["facebook"] is aggregator
        assert routes["gbp"] is aggregator
        assert aggregator.supports_idempotency is True
        assert aggregator.publishes_ahead is False
        linkedin = routes["linkedin"]
        assert isinstance(linkedin, pub("export").ExportPublisher)
        assert not isinstance(linkedin, pub("aggregator").AggregatorPublisher)
        assert linkedin.publishes_ahead is True

    async def test_fr_h8_5_fake_mode_round_trip_without_the_network(self) -> None:
        aggregator = importlib.import_module("app.providers.aggregator")
        client = aggregator.build_aggregator(Settings(_env_file=None))
        assert client.fake is not None
        key = await client.create_profile(str(BRAND_ID))
        back = f"http://localhost:5111/settings/social-accounts?brand={BRAND_ID}"
        assert await client.connect_url(key, back) == back
        linked = await client.linked_accounts(key)
        assert set(linked) == {"instagram", "facebook", "gbp"}
        result = await client.post(
            key,
            platform="gbp",
            text="Tonkotsu tonight",
            media_urls=["https://media.example/ramen.png"],
            first_comment=None,
            link="https://nori.example/menu",
            idempotency_key=f"{VARIANT_ID}:1",
        )
        assert result.remote_id
        assert len(client.fake.posts) == 1

    def test_fr_h8_5_real_mode_builds_a_network_client(self) -> None:
        aggregator = importlib.import_module("app.providers.aggregator")
        client = aggregator.build_aggregator(real_settings())
        assert isinstance(
            client, importlib.import_module(aggregator.__name__ + ".client").AggregatorClient
        )
        assert client.fake is None


class TestFR_I1:
    # AC 4: the Publisher interface carries the brand, the platform and the profile key
    async def test_fr_i1_4_fake_publisher_returns_the_fixed_metrics(self) -> None:
        fake = pub("fake").FakePublisher()
        got = await fake.fetch_metrics(
            "x", brand_id=BRAND_ID, platform="instagram", aggregator_profile_key=None
        )
        assert got == pub("base").PostMetrics(100, 80, 10, 2, 1, 1, 5)

    async def test_fr_i1_4_export_publisher_returns_none(self, tmp_path: Path) -> None:
        publisher = pub("export").ExportPublisher(storage(tmp_path))
        got = await publisher.fetch_metrics(
            "x", brand_id=BRAND_ID, platform="linkedin", aggregator_profile_key=None
        )
        assert got is None

    async def test_fr_i1_4_aggregator_publisher_without_a_key_returns_none(
        self, tmp_path: Path
    ) -> None:
        routes = pub().build_publishers(Settings(_env_file=None), storage(tmp_path))
        got = await routes["instagram"].fetch_metrics(
            "fake-post-0123456789abcdef",
            brand_id=BRAND_ID,
            platform="instagram",
            aggregator_profile_key=None,
        )
        assert got is None

    @pytest.mark.parametrize("name", ["base", "fake", "export", "aggregator"])
    def test_fr_i1_4_every_publisher_has_the_new_signature(self, name: str) -> None:
        cls = {
            "base": lambda: pub("base").Publisher,
            "fake": lambda: pub("fake").FakePublisher,
            "export": lambda: pub("export").ExportPublisher,
            "aggregator": lambda: pub("aggregator").AggregatorPublisher,
        }[name]()
        params = inspect.signature(cls.fetch_metrics).parameters
        assert list(params) == [
            "self",
            "remote_id",
            "brand_id",
            "platform",
            "aggregator_profile_key",
        ]
        assert all(params[n].kind is inspect.Parameter.KEYWORD_ONLY for n in list(params)[2:])

    def test_fr_i1_4_every_metric_may_be_null(self) -> None:
        metrics = pub("base").PostMetrics
        names = [f.name for f in dataclasses.fields(metrics)]
        assert names == ["impressions", "reach", "likes", "comments", "shares", "saves", "clicks"]
        assert metrics(*[None] * 7) == metrics(None, None, None, None, None, None, None)
        for f in dataclasses.fields(metrics):
            assert "None" in str(f.type), f.name
