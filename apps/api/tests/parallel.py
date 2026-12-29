"""The API suite in one process per CPU, each on a database of its own: `python -m tests.parallel`.

Every process collects all the tests and runs its share (`pytest_collection_modifyitems` in
conftest.py), so a new test needs nothing. Without DATABASE_URL each starts its own testcontainer.
"""

import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from sqlalchemy.engine import make_url

from tests.conftest import _admin

MINIMUM_COVERAGE = 70


def main() -> int:
    shards = min(4, os.cpu_count() or 1)
    url = os.environ.get("DATABASE_URL")
    names = [f"test_{uuid.uuid4().hex[:8]}_{n}" for n in range(shards)] if url else []
    with tempfile.TemporaryDirectory(prefix="automarketer-tests-") as tmp:
        root = Path(tmp)
        running: list[subprocess.Popen[bytes]] = []
        try:
            for n in range(shards):
                (root / str(n)).mkdir()
                env = {
                    **os.environ,
                    "TEST_SHARD": f"{n}/{shards}",
                    "TMPDIR": str(root / str(n)),
                    "COVERAGE_FILE": str(root / f".coverage.{n}"),
                }
                if url:
                    _admin(url, f'CREATE DATABASE "{names[n]}"')
                    own = make_url(url).set(database=names[n])
                    env["DATABASE_URL"] = own.render_as_string(hide_password=False)
                command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
                with (root / f"{n}.log").open("wb") as log:
                    running.append(
                        subprocess.Popen(  # noqa: S603
                            [*command, "--cov=app", "--cov-report="],
                            env=env,
                            stdout=log,
                            stderr=subprocess.STDOUT,
                        )
                    )
            codes = [process.wait() for process in running]
        finally:
            for process in running:
                process.kill()
                process.wait()
            for name in names:
                _admin(url or "", f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        for n in range(shards):
            print(f"== tests, part {n + 1} of {shards}", flush=True)
            print((root / f"{n}.log").read_text(errors="replace"), flush=True)
        coverage = [sys.executable, "-m", "coverage"]
        data = f"--data-file={root / 'all'}"
        parts = [str(root / f".coverage.{n}") for n in range(shards)]
        subprocess.run([*coverage, "combine", "-q", data, *parts], check=True)  # noqa: S603
        report = [*coverage, "report", data, f"--fail-under={MINIMUM_COVERAGE}"]
        covered = subprocess.run(report, check=False).returncode  # noqa: S603
    return 1 if any(codes) or covered else 0


if __name__ == "__main__":
    sys.exit(main())
