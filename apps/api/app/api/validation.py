"""Control-character checks for request text that ends up in JSONB, which rejects NUL."""

import re

from pydantic import AfterValidator

CONTROL_CHARS = r"\x00-\x1f\x7f-\x9f"  # C0 and C1, as the body of a regex character class
# Single-line text; TEXT_CONTROL lets multi-line text keep tab, CR and LF.
CONTROL = re.compile(f"[{CONTROL_CHARS}]")
TEXT_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def refuse(pattern: re.Pattern[str]) -> AfterValidator:
    def check(value: str) -> str:
        if pattern.search(value):
            raise ValueError("must not contain control characters")
        return value

    return AfterValidator(check)
