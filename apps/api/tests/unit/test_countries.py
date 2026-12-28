"""The web's country list (FR-D6) is exactly the countries the API has holidays for."""

import re
from pathlib import Path

import holidays

COUNTRIES = Path(__file__).resolve().parents[3] / "web" / "lib" / "countries.ts"


def test_fr_d6_the_web_lists_the_countries_with_a_holiday_calendar() -> None:
    (block,) = re.findall(r"const CODES = `([^`]*)`", COUNTRIES.read_text(encoding="utf-8"))
    codes = block.split()
    assert len(codes) == len(set(codes))
    assert set(codes) == set(holidays.list_supported_countries(include_aliases=False))
