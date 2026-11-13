"""NFR-T3: the test-side controls of the V0 journey (tests/e2e/worker.py and ctl.py).

The e2e modules are imported by name inside the tests, so a missing module fails the test that
needs it instead of the whole file. No database and no network: engine factories are patched."""

import functools
import importlib
import inspect
import json
import runpy
import signal
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.core.settings import get_settings
from app.providers.email.base import Email
from app.workers.handlers import HANDLERS
from tests.helpers import REAL_ENV

LOCAL_DB = "postgresql+asyncpg://u:p@localhost:5432/db"
BOT_ID = str(uuid.uuid4())


def mod(name: str) -> Any:
    return importlib.import_module(name)


def email_of(**kw: Any) -> Email:
    return Email(**kw)


@pytest.fixture(autouse=True)
def fake_env(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("PROVIDERS", "fake")
    monkeypatch.setenv("DATABASE_URL", LOCAL_DB)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def engines(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """Patches every create_async_engine an entry point could use; records each call."""
    calls: list[tuple[Any, ...]] = []

    def boom(*args: Any, **kwargs: Any) -> Any:
        calls.append(args)
        raise AssertionError("an engine was created before the guard refused")

    monkeypatch.setattr("sqlalchemy.ext.asyncio.create_async_engine", boom)
    monkeypatch.setattr("app.worker.create_async_engine", boom)
    return calls


@pytest.fixture
def restored_signals() -> Iterator[None]:
    """main() installs SIGINT/SIGTERM handlers (signal.signal on Windows) bound to the test's
    loop; put the previous ones back so a later Ctrl-C never reaches a closed loop."""
    saved = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    yield
    for sig, handler in saved.items():
        if handler is not None:
            signal.signal(sig, handler)


def run_entry(name: str, *argv: str) -> int | str | None:
    """Runs `python -m <name> argv` in-process and returns the SystemExit code."""
    sys.modules.pop(name, None)
    old = sys.argv
    sys.argv = [name, *argv]
    try:
        runpy.run_module(name, run_name="__main__")
    except SystemExit as exit_:
        return exit_.code
    finally:
        sys.argv = old
    raise AssertionError(f"{name} did not exit")


class TestNFR_T3:
    def test_nfr_t3_10_every_client_handler_is_bound_to_the_fixture_client(self) -> None:
        client, email = object(), object()

        async def extra(ctx: Any, payload: Any, *, client: Any = None) -> None: ...

        async def digest(
            ctx: Any, payload: Any, *, email: Any = None, storage: Any = None
        ) -> None: ...

        base: dict[str, Any] = {**HANDLERS, "extra_http": extra, "digest": digest}
        bound = mod("tests.e2e.worker").e2e_handlers(base, client, email)

        assert set(bound) == set(base)
        takes_client = {k for k, h in base.items() if "client" in inspect.signature(h).parameters}
        assert {"crawl", "post_generation", "post_regeneration", "review_check", "extra_http"} <= (
            takes_client
        )
        for key in takes_client:
            assert isinstance(bound[key], functools.partial), key
            assert bound[key].func is base[key], key
            assert bound[key].keywords["client"] is client, key
        assert isinstance(bound["digest"], functools.partial)
        assert bound["digest"].func is digest
        assert bound["digest"].keywords["email"] is email
        for key in set(base) - takes_client - {"digest"}:
            assert bound[key] is base[key], key
        # the real map is left alone
        assert all(not isinstance(h, functools.partial) for h in HANDLERS.values())

    async def test_nfr_t3_11_outbox_appends_one_json_line_per_email(self, tmp_path: Path) -> None:
        path = tmp_path / "outbox.jsonl"
        outbox = mod("tests.e2e.worker").OutboxEmail(path)
        sent = [
            {"to": "a@example.com", "subject": "One", "text": "plain", "html": "<p>plain</p>"},
            {
                "to": "b@example.com",
                "subject": "Deux",
                "text": "Crème brûlée ✓",
                "html": "<b>é</b>",
            },
        ]
        for fields in sent:
            await outbox.send(email_of(**fields))

        raw = path.read_bytes().decode("utf-8")
        assert raw.endswith("\n")
        lines = raw.split("\n")[:-1]
        assert len(lines) == 2
        assert [json.loads(line) for line in lines] == sent
        assert "Crème brûlée ✓" in raw  # ensure_ascii=False

    @pytest.mark.parametrize("entry", ["tests.e2e.ctl", "tests.e2e.worker"])
    def test_nfr_t3_12_guard_refuses_real_providers(
        self, entry: str, monkeypatch: pytest.MonkeyPatch, engines: list[Any], tmp_path: Path
    ) -> None:
        for name, value in REAL_ENV.items():
            monkeypatch.setenv(name, value)
        get_settings.cache_clear()
        # A complete real configuration on a loopback database: only the providers check refuses.
        assert get_settings().providers == "real"
        argv = (
            ["digest-due", BOT_ID] if entry.endswith("ctl") else ["--outbox", str(tmp_path / "o")]
        )
        assert run_entry(entry, *argv) == 2
        assert engines == []

    @pytest.mark.parametrize("entry", ["tests.e2e.ctl", "tests.e2e.worker"])
    def test_nfr_t3_12_guard_refuses_a_remote_database(
        self, entry: str, monkeypatch: pytest.MonkeyPatch, engines: list[Any], tmp_path: Path
    ) -> None:
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@db.example.com:5432/db")
        get_settings.cache_clear()
        argv = (
            ["digest-due", BOT_ID] if entry.endswith("ctl") else ["--outbox", str(tmp_path / "o")]
        )
        assert run_entry(entry, *argv) == 2
        assert engines == []

    @pytest.mark.parametrize("entry", ["tests.e2e.ctl", "tests.e2e.worker"])
    def test_nfr_t3_12_guard_refuses_an_invalid_configuration(
        self,
        entry: str,
        monkeypatch: pytest.MonkeyPatch,
        engines: list[Any],
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("DATABASE_URL", "postgresql://u:secret@localhost:5432/db")
        get_settings.cache_clear()
        argv = (
            ["digest-due", BOT_ID] if entry.endswith("ctl") else ["--outbox", str(tmp_path / "o")]
        )
        assert run_entry(entry, *argv) == 2
        assert engines == []
        err = capsys.readouterr().err
        assert err.count("\n") == 1 and "DATABASE_URL" in err
        assert "secret" not in err

    @pytest.mark.parametrize("command", ["digest-due", "publish-due"])
    def test_nfr_t3_12_ctl_refuses_an_id_that_is_not_a_uuid(
        self, command: str, engines: list[Any]
    ) -> None:
        assert run_entry("tests.e2e.ctl", command, "not-a-uuid") == 2
        assert run_entry("tests.e2e.ctl", command, "1; DROP TABLE brands") == 2
        assert engines == []

    def test_nfr_t3_12_ctl_short_link_refuses_an_unknown_platform(self, engines: list[Any]) -> None:
        assert run_entry("tests.e2e.ctl", "short-link", BOT_ID, "tiktok") == 2
        assert run_entry("tests.e2e.ctl", "short-link", "not-a-uuid", "facebook") == 2
        assert engines == []

    async def test_nfr_t3_13_main_forwards_handlers_and_tick_interval(
        self, monkeypatch: pytest.MonkeyPatch, restored_signals: None
    ) -> None:
        worker = mod("app.worker")
        built: list[dict[str, Any]] = []

        class Engine:
            async def dispose(self) -> None: ...

        class StubWorker:
            def __init__(self, engine: Any, **kwargs: Any) -> None:
                built.append(kwargs)

            def stop(self) -> None: ...

            async def run(self) -> None: ...

        monkeypatch.setattr(worker, "Worker", StubWorker)
        monkeypatch.setattr(worker, "create_async_engine", lambda *a, **k: Engine())

        await worker.main()
        assert built[0]["handlers"] is HANDLERS
        assert built[0]["tick_interval"] == 30

        custom: dict[str, Any] = {"noop": HANDLERS["noop"]}
        await worker.main(handlers=custom, tick_interval=1)
        assert built[1]["handlers"] is custom
        assert built[1]["tick_interval"] == 1
        for kwargs in built:
            assert isinstance(kwargs["tick"], functools.partial)
            assert kwargs["tick"].func is worker.tick
