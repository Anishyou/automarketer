import pytest

from app.core.settings import Settings


def test_providers_default_to_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROVIDERS", raising=False)
    assert Settings(_env_file=None).providers == "fake"
