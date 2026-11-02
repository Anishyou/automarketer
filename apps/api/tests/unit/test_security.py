import hashlib
import importlib
from typing import Any

import pytest

from tests.helpers import accounts


def security() -> Any:
    return importlib.import_module("app.core.security")


class TestFR_A1:
    def test_fr_a1_5_normalize_email_idna_and_lowercase(self) -> None:
        assert accounts().normalize_email(" Maya@Exämple.COM ") == "maya@xn--exmple-cua.com"

    def test_fr_a1_5_normalize_email_rejects_non_ascii_local_part(self) -> None:
        with pytest.raises(ValueError):
            accounts().normalize_email("mäya@example.com")

    def test_fr_a1_5_normalize_email_rejects_garbage(self) -> None:
        with pytest.raises(ValueError):
            accounts().normalize_email("not-an-email")

    def test_fr_a1_5_hash_password_is_argon2id(self) -> None:
        assert security().hash_password("correct horse").startswith("$argon2id$")

    def test_fr_a1_5_verify_password(self) -> None:
        sec = security()
        hashed = sec.hash_password("correct horse")
        assert sec.verify_password(hashed, "correct horse") is True
        assert sec.verify_password(hashed, "wrong horse!!") is False
        assert sec.verify_password("not-a-hash", "correct horse") is False

    def test_fr_a1_5_session_tokens(self) -> None:
        sec = security()
        token = sec.new_session_token()
        assert token != sec.new_session_token()
        assert len(token) >= 43
        assert sec.hash_token(token) == hashlib.sha256(token.encode()).hexdigest()
