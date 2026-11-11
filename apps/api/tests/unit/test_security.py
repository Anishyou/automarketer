import base64
import hashlib
import importlib
import os
import uuid
from typing import Any

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.settings import Settings
from tests.helpers import BRAND_ID, accounts, real_settings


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


OTHER_BRAND = uuid.UUID("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a60")
PLAINTEXT = "fake-profile-0123456789abcdef"


def aad(brand_id: uuid.UUID = BRAND_ID) -> bytes:
    value: bytes = importlib.import_module("app.domain.social_accounts").profile_key_aad(brand_id)
    return value


class TestNFR_S6:
    # AC 15 (unit): SecretBox
    def test_nfr_s6_15_secret_box_round_trip_and_layout(self) -> None:
        key = os.urandom(32)
        box = security().SecretBox(key)
        blob = box.encrypt(PLAINTEXT, aad())
        assert isinstance(blob, bytes)
        assert blob[0] == 0x01
        assert len(blob) == 1 + 12 + len(PLAINTEXT.encode()) + 16
        assert PLAINTEXT.encode() not in blob
        assert box.decrypt(blob, aad()) == PLAINTEXT
        # AES-256-GCM over version || nonce || ciphertext || tag
        assert AESGCM(key).decrypt(blob[1:13], blob[13:], aad()) == PLAINTEXT.encode()

    def test_nfr_s6_15_secret_box_aad_has_the_purpose_label_and_brand(self) -> None:
        assert aad() == b"aggregator_profiles.profile_key:" + BRAND_ID.bytes

    def test_nfr_s6_15_secret_box_encrypting_twice_differs(self) -> None:
        box = security().SecretBox(os.urandom(32))
        first, second = box.encrypt(PLAINTEXT, aad()), box.encrypt(PLAINTEXT, aad())
        assert first != second
        assert first[1:13] != second[1:13]
        assert box.decrypt(first, aad()) == box.decrypt(second, aad()) == PLAINTEXT

    @pytest.mark.parametrize(
        "case",
        [
            "other_brand",
            "other_purpose",
            "flipped_byte",
            "flipped_tag",
            "28_bytes",
            "wrong_version",
            "other_key",
            "bad_utf8",
            "empty",
        ],
    )
    def test_nfr_s6_15_secret_box_unreadable(self, case: str) -> None:
        sec = security()
        key = os.urandom(32)
        box = sec.SecretBox(key)
        blob = box.encrypt(PLAINTEXT, aad())
        using = aad()
        if case == "other_brand":
            using = aad(OTHER_BRAND)
        elif case == "other_purpose":
            using = b"other_table.secret:" + BRAND_ID.bytes
        elif case == "flipped_byte":
            blob = blob[:14] + bytes([blob[14] ^ 0x01]) + blob[15:]
        elif case == "flipped_tag":
            blob = blob[:-1] + bytes([blob[-1] ^ 0x80])
        elif case == "28_bytes":
            blob = blob[:28]
        elif case == "wrong_version":
            blob = bytes([0x02]) + blob[1:]
        elif case == "other_key":
            blob = sec.SecretBox(os.urandom(32)).encrypt(PLAINTEXT, aad())
        elif case == "bad_utf8":
            nonce = os.urandom(12)
            blob = bytes([0x01]) + nonce + AESGCM(key).encrypt(nonce, bytes([0xFF, 0xFE]), aad())
        elif case == "empty":
            blob = b""
        with pytest.raises(sec.SecretUnreadable):
            box.decrypt(blob, using)

    def test_nfr_s6_15_secret_box_29_bytes_is_the_minimum(self) -> None:
        box = security().SecretBox(os.urandom(32))
        blob = box.encrypt("", aad())
        assert len(blob) == 29
        assert box.decrypt(blob, aad()) == ""

    def test_nfr_s6_15_secret_box_from_settings(self) -> None:
        sec = security()
        key = os.urandom(32)
        configured = real_settings(token_encryption_key=base64.b64encode(key).decode())
        blob = sec.secret_box(configured).encrypt(PLAINTEXT, aad())
        assert sec.SecretBox(key).decrypt(blob, aad()) == PLAINTEXT

    def test_nfr_s6_15_secret_box_fake_mode_key_is_fixed(self) -> None:
        sec = security()
        one = sec.secret_box(Settings(_env_file=None))
        two = sec.secret_box(Settings(_env_file=None))
        assert two.decrypt(one.encrypt(PLAINTEXT, aad()), aad()) == PLAINTEXT
