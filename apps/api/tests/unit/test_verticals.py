import importlib
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from app.providers.image.base import PromptSpec

NAMES = {"restaurant", "nightlife", "salon", "events", "default"}


def mod() -> Any:
    return importlib.import_module("app.services.strategy.verticals")


def shipped() -> Path:
    return Path(mod().__file__).with_name("verticals.yaml")


class TestFR_B6:
    def test_fr_b6_9_shipped_guides_load_and_fit_prompt_spec(self) -> None:
        guides = mod().load_guides(shipped())
        assert set(guides) == NAMES
        for g in guides.values():
            assert g.must
            assert g.avoid
            assert g.angles
            PromptSpec(subject="x", must=g.must, avoid=g.avoid)

    def test_fr_b6_10_guide_for(self) -> None:
        m = mod()
        guides = m.load_guides(shipped())
        assert m.guide_for(" Salon ") == guides["salon"]
        assert m.guide_for("florist") == guides["default"]
        assert m.guide_for(None) == guides["default"]
        canned = json.loads(
            importlib.import_module("app.providers.text.fake").CANNED["BrandProfile"]
        )
        assert m.guide_for(canned["industry"]["value"]["vertical"]) == guides["restaurant"]

    @pytest.mark.parametrize(
        ("case", "error"),
        [
            ("unknown_key", ValidationError),
            ("no_default", ValueError),
            ("long_item", ValidationError),
            # safe_load refuses the tag; unsafe_load would call os.system and raise TypeError.
            ("python_tag", yaml.constructor.ConstructorError),
        ],
    )
    def test_fr_b6_11_load_guides_rejects_bad_files(
        self, case: str, error: type[Exception], tmp_path: Path
    ) -> None:
        ok = "  must: [a]\n  avoid: [b]\n  angles: [c]\n"
        long_item = "x" * 81
        files = {
            "unknown_key": f"default:\n{ok}  musts: [x]\n",
            "no_default": f"salon:\n{ok}",
            "long_item": f"default:\n  must: ['{long_item}']\n  avoid: [b]\n  angles: [c]\n",
            "python_tag": f"default:\n{ok}evil: !!python/object:os.system {{}}\n",
        }
        path = tmp_path / "v.yaml"
        path.write_text(files[case])
        with pytest.raises(error):
            mod().load_guides(path)
