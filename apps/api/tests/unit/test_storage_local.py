import tempfile
from pathlib import Path
from typing import Any

import pytest

from app.core.settings import Settings
from tests.helpers import BAD_KEYS, VALID_KEY, storage_mod

REPO_ROOT = Path(__file__).resolve().parents[4]


def local(root: Path) -> Any:
    """Built through the factory so the test does not depend on extra constructor arguments."""
    storage = storage_mod("").build_storage(Settings(_env_file=None, storage_local_root=root))
    assert isinstance(storage, storage_mod("local").LocalDiskStorage)
    return storage


def tree(path: Path) -> list[str]:
    return sorted(p.relative_to(path).as_posix() for p in path.rglob("*"))


class TestNFR_S2:
    @pytest.mark.parametrize("method", ["put", "get", "delete", "signed_url"])
    @pytest.mark.parametrize("key", BAD_KEYS.values(), ids=BAD_KEYS.keys())
    async def test_nfr_s2_3_bad_key_raises_and_writes_nothing(
        self, tmp_path: Path, method: str, key: str
    ) -> None:
        storage = storage_mod("local").LocalDiskStorage(root=tmp_path / "root")
        before = tree(tmp_path)
        args = (key, b"x") if method == "put" else (key,)
        with pytest.raises(storage_mod("base").InvalidKey):
            await getattr(storage, method)(*args)
        assert tree(tmp_path) == before


class TestNFR_P4:
    async def test_nfr_p4_5_round_trip(self, tmp_path: Path) -> None:
        storage = local(tmp_path / "root")
        await storage.put(VALID_KEY, b"abc")
        assert await storage.get(VALID_KEY) == b"abc"
        await storage.put(VALID_KEY, b"second")
        assert await storage.get(VALID_KEY) == b"second"
        await storage.delete(VALID_KEY)
        with pytest.raises(storage_mod("base").ObjectNotFound):
            await storage.get(VALID_KEY)
        await storage.delete(VALID_KEY)

    async def test_nfr_p4_5_get_missing_raises_object_not_found(self, tmp_path: Path) -> None:
        with pytest.raises(storage_mod("base").ObjectNotFound):
            await local(tmp_path / "root").get(VALID_KEY)

    async def test_nfr_p4_5_check_passes_on_a_usable_root(self, tmp_path: Path) -> None:
        await local(tmp_path / "root").check()

    def test_nfr_p4_15_default_backend_is_local_under_the_temp_dir(self) -> None:
        settings = Settings(_env_file=None)
        fields = settings.model_dump()
        assert fields["storage_backend"] == "local"
        assert fields["storage_local_root"].is_relative_to(Path(tempfile.gettempdir()))
        storage = storage_mod("").build_storage(settings)
        assert isinstance(storage, storage_mod("local").LocalDiskStorage)

    def test_nfr_p4_17_claude_md_documents_storage(self) -> None:
        text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        assert "apps/api/app/providers/storage/" in text
        assert "STORAGE_BACKEND" in text
        assert "S3_BUCKET" in text


class TestFR_C5:
    @pytest.mark.parametrize("expires_in", [0, -1, 604801])
    async def test_fr_c5_8_local_rejects_out_of_range_expiry(
        self, tmp_path: Path, expires_in: int
    ) -> None:
        with pytest.raises(ValueError, match=r"."):
            await local(tmp_path / "root").signed_url(VALID_KEY, expires_in=expires_in)

    @pytest.mark.parametrize("expires_in", [1, 900, 604800])
    async def test_fr_c5_8_local_accepts_in_range_expiry(
        self, tmp_path: Path, expires_in: int
    ) -> None:
        url = await local(tmp_path / "root").signed_url(VALID_KEY, expires_in=expires_in)
        assert VALID_KEY in url
        assert "expires=" in url
        assert "sig=" in url
