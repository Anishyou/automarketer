import pytest
from alembic.script import ScriptDirectory

from tests.helpers import API_ROOT, alembic_config


class TestNFR_R8:
    def test_nfr_r8_12_single_alembic_head(self) -> None:
        assert len(ScriptDirectory.from_config(alembic_config()).get_heads()) == 1

    def test_nfr_r8_13_every_revision_downgrade_raises(self) -> None:
        revisions = list(ScriptDirectory.from_config(alembic_config()).walk_revisions())
        assert revisions, "no revisions found"
        for rev in revisions:
            with pytest.raises(NotImplementedError):
                rev.module.downgrade()

    def test_nfr_r8_13_template_downgrade_raises(self) -> None:
        mako = (API_ROOT / "alembic" / "script.py.mako").read_text(encoding="utf-8")
        assert "raise NotImplementedError" in mako


class TestFR_B8:
    def test_fr_b8_19_brands_crawl_pages_revision_exists_and_downgrade_raises(self) -> None:
        revisions = list(ScriptDirectory.from_config(alembic_config()).walk_revisions())
        found = [r for r in revisions if str(r.path).endswith("_brands_crawl_pages.py")]
        assert len(found) == 1
        assert found[0].down_revision == "73ca81a9482c"
        with pytest.raises(NotImplementedError):
            found[0].module.downgrade()


class TestFR_B3:
    def test_fr_b3_15_crawl_pages_extraction_revision_exists_and_downgrade_raises(self) -> None:
        revisions = list(ScriptDirectory.from_config(alembic_config()).walk_revisions())
        found = [r for r in revisions if str(r.path).endswith("_crawl_pages_extraction.py")]
        assert len(found) == 1
        assert found[0].down_revision == "eaca228b71d6"
        with pytest.raises(NotImplementedError):
            found[0].module.downgrade()
