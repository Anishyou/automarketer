"""Email providers (FR-N1). The build's modules are imported at call time."""

import importlib
from typing import Any

import aiosmtplib
import pytest

from app.core.settings import Settings
from tests.helpers import real_settings


def mod(name: str) -> Any:
    return importlib.import_module(f"app.providers.email{name}")


class TestFR_N1:
    def test_fr_n1_build_email_follows_providers(self) -> None:
        fake = mod("").build_email(Settings(_env_file=None))
        assert isinstance(fake, mod(".fake").FakeEmailProvider)
        real = mod("").build_email(real_settings())
        assert isinstance(real, mod(".smtp").SmtpEmailProvider)

    async def test_fr_n1_fake_records_sent_mail(self) -> None:
        fake = mod(".fake").FakeEmailProvider()
        email = mod(".base").Email(to="a@b.co", subject="s", text="t")
        await fake.send(email)
        assert fake.sent == [email]

    def provider(self) -> Any:
        s = real_settings(
            smtp_port=2525,
            smtp_username="user",
            smtp_password="pw",  # noqa: S106
        )
        return mod("").build_email(s)

    async def test_fr_n1_smtp_sends_one_message_with_starttls(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[tuple[Any, dict[str, Any]]] = []

        async def fake_send(message: Any, **kw: Any) -> None:
            calls.append((message, kw))

        monkeypatch.setattr(aiosmtplib, "send", fake_send)
        await self.provider().send(mod(".base").Email(to="a@b.co", subject="Hello", text="Body"))
        assert len(calls) == 1
        message, kw = calls[0]
        assert message["From"] == "hi@example.com"
        assert message["To"] == "a@b.co"
        assert message["Subject"] == "Hello"
        assert kw["start_tls"] is True
        assert kw["hostname"] == "smtp.example.com"
        assert kw["port"] == 2525
        assert kw["username"] == "user"
        assert kw["password"] == "pw"  # noqa: S105

    @pytest.mark.parametrize(
        "exc", [aiosmtplib.SMTPException("x"), OSError("down"), TimeoutError()]
    )
    async def test_fr_n1_smtp_failures_become_email_error(
        self, monkeypatch: pytest.MonkeyPatch, exc: Exception
    ) -> None:
        async def boom(message: Any, **kw: Any) -> None:
            raise exc

        monkeypatch.setattr(aiosmtplib, "send", boom)
        with pytest.raises(mod(".base").EmailError):
            await self.provider().send(mod(".base").Email(to="a@b.co", subject="s", text="t"))


class TestFR_G6_Multipart:
    async def sent(self, monkeypatch: pytest.MonkeyPatch, **email: Any) -> Any:
        calls: list[Any] = []

        async def fake_send(message: Any, **kw: Any) -> None:
            calls.append(message)

        monkeypatch.setattr(aiosmtplib, "send", fake_send)
        provider = mod("").build_email(real_settings())
        await provider.send(mod(".base").Email(to="a@b.co", subject="Hello", **email))
        assert len(calls) == 1
        return calls[0]

    async def test_fr_g6_17_html_sends_multipart_alternative(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        message = await self.sent(monkeypatch, text="Plain body", html="<p>Rich body</p>")
        assert message.get_content_type() == "multipart/alternative"
        parts = list(message.iter_parts())
        assert [p.get_content_type() for p in parts] == ["text/plain", "text/html"]
        assert parts[0].get_content().strip() == "Plain body"
        assert parts[1].get_content().strip() == "<p>Rich body</p>"
        assert message["Subject"] == "Hello"

    async def test_fr_g6_17_without_html_sends_one_plain_text_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert mod(".base").Email(to="a@b.co", subject="s", text="t").html is None
        message = await self.sent(monkeypatch, text="Plain body")
        assert message.get_content_type() == "text/plain"
        assert not message.is_multipart()
        assert message.get_content().strip() == "Plain body"
