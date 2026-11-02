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
