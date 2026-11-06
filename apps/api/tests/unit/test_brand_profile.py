import copy
import importlib
import json
from typing import Any

import pytest
from openai.lib._pydantic import to_strict_json_schema
from pydantic import ValidationError


def brands() -> Any:
    return importlib.import_module("app.domain.brands")


def canned() -> dict[str, Any]:
    fake = importlib.import_module("app.providers.text.fake")
    data: dict[str, Any] = json.loads(fake.CANNED["BrandProfile"])
    return data


class TestFR_B4:
    def test_fr_b4_1_canned_profile_validates_and_schema_is_strict_safe(self) -> None:
        fake = importlib.import_module("app.providers.text.fake")
        brands().BrandProfile.model_validate_json(fake.CANNED["BrandProfile"])
        schema = json.dumps(to_strict_json_schema(brands().BrandProfile))
        assert "maxLength" not in schema

    @pytest.mark.parametrize("case", ["colour", "confidence", "audiences"])
    def test_fr_b4_2_invalid_profiles_fail(self, case: str) -> None:
        data = copy.deepcopy(canned())
        if case == "colour":
            data["colours"]["value"] = ["red"]
        elif case == "confidence":
            data["name"]["confidence"] = 1.5
        else:
            data["audiences"]["value"] = data["audiences"]["value"][:1]
        with pytest.raises(ValidationError):
            brands().BrandProfile.model_validate(data)
