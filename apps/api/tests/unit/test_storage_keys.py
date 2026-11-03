import re
import uuid

import pytest

from tests.helpers import ASSET_ID, BAD_KEYS, BRAND_ID, VALID_KEY, WS_ID, storage_mod

UUID_RE = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


class TestNFR_S2:
    def test_nfr_s2_1_asset_key_has_the_fixed_shape(self) -> None:
        key = storage_mod("keys").asset_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "jpg")
        assert re.fullmatch(rf"ws/{UUID_RE}/brand/{UUID_RE}/asset/{UUID_RE}\.jpg", key)

    def test_nfr_s2_1_asset_key_uses_the_given_ids(self) -> None:
        assert storage_mod("keys").asset_key(WS_ID, BRAND_ID, ASSET_ID, "jpg") == VALID_KEY

    @pytest.mark.parametrize("position", [0, 1, 2])
    def test_nfr_s2_1_str_id_raises_type_error(self, position: int) -> None:
        ids: list[object] = [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]
        ids[position] = "../x"
        with pytest.raises(TypeError):
            storage_mod("keys").asset_key(*ids, "jpg")

    @pytest.mark.parametrize("ext", ["../x", "jp/g", "jp\\g", "jpg\x00", "JPG", "exe", ""])
    def test_nfr_s2_1_bad_ext_raises_invalid_key(self, ext: str) -> None:
        keys = storage_mod("keys")
        with pytest.raises(storage_mod("base").InvalidKey):
            keys.asset_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), ext)

    @pytest.mark.parametrize(
        "ext", ["jpg", "png", "webp", "gif", "mp4", "webm", "mov", "woff2", "ttf", "otf"]
    )
    def test_nfr_s2_1_every_mapped_ext_round_trips_through_validate_key(self, ext: str) -> None:
        keys = storage_mod("keys")
        key = keys.asset_key(WS_ID, BRAND_ID, ASSET_ID, ext)
        assert keys.validate_key(key) == key

    def test_nfr_s2_1_content_types(self) -> None:
        keys = storage_mod("keys")
        assert keys.content_type_for(VALID_KEY) == "image/jpeg"
        assert keys.content_type_for(VALID_KEY.replace(".jpg", ".mov")) == "video/quicktime"

    @pytest.mark.parametrize("key", BAD_KEYS.values(), ids=BAD_KEYS.keys())
    def test_nfr_s2_2_validate_key_rejects_bad_key(self, key: str) -> None:
        with pytest.raises(storage_mod("base").InvalidKey):
            storage_mod("keys").validate_key(key)

    def test_nfr_s2_2_validate_key_accepts_a_valid_key(self) -> None:
        assert storage_mod("keys").validate_key(VALID_KEY) == VALID_KEY

    def test_nfr_s2_2_exception_types(self) -> None:
        base = storage_mod("base")
        assert issubclass(base.InvalidKey, ValueError)
        assert issubclass(base.ObjectNotFound, LookupError)
