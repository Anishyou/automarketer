"""NFR-S9: the dependency audits run in `make lint` in CI, and no tracked file holds a secret."""

import re
import subprocess

import pytest

from tests.helpers import API_ROOT

REPO_ROOT = API_ROOT.parent.parent

# Formats that are only ever real credentials (git grep -P). Placeholders in tests are shorter.
SECRETS = {
    "private key": r"-----BEGIN ([A-Z]+ )*PRIVATE KEY-----",
    "AWS access key": r"\bA(KIA|SIA)[0-9A-Z]{16}\b",
    "GitHub token": r"\b(gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{50,})",
    "OpenAI or Anthropic key": r"\bsk-[A-Za-z0-9_-]{32,}",
    "Slack token": r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}",
    "Google API key": r"\bAIza[A-Za-z0-9_-]{35}",
    "Stripe live key": r"\b[rs]k_live_[A-Za-z0-9]{20,}",
}
# Put together here, so this file never matches itself.
EXAMPLES = {
    "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
    "AWS access key": "AKIA" + "A1B2" * 4,
    "GitHub token": "ghp_" + "a1B2" * 9,
    "OpenAI or Anthropic key": "sk-" + "proj-" + "a1B2" * 10,
    "Slack token": "xoxb-" + "1234567890-abc",
    "Google API key": "AIza" + "a1B2c" * 7,
    "Stripe live key": "sk_live_" + "a1B2" * 6,
}


class TestNFR_S9:
    def test_nfr_s9_ci_audits_dependencies_through_make_lint(self) -> None:
        makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
        assert re.search(r"^AUDIT \?= 1$", makefile, re.MULTILINE)
        lint = re.split(r"\n(?=\S+:)", makefile[makefile.index("\nlint:") + 1 :])[0]
        assert "uv run pip-audit" in lint
        assert "pnpm audit --audit-level high" in lint
        workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        assert re.search(r"^\s*- run: make lint$", workflow, re.MULTILINE)
        assert "AUDIT" not in workflow  # an env var would override the Makefile's default

    def test_nfr_s9_security_policy_exists(self) -> None:
        text = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")
        assert "private security advisory" in text

    @pytest.mark.parametrize("kind", SECRETS)
    def test_nfr_s9_no_secret_in_a_tracked_file(self, kind: str) -> None:
        assert re.search(SECRETS[kind], EXAMPLES[kind])  # the pattern works
        # -l: a failure names the files and never prints the secret.
        found = subprocess.run(  # noqa: S603
            ["git", "grep", "-lIP", "-e", SECRETS[kind]],  # noqa: S607
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        assert found.returncode in (0, 1), found.stderr
        assert found.stdout.splitlines() == [], f"{kind} in a tracked file"
