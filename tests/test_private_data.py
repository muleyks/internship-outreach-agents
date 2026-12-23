"""Guardrail 1. Mistake it prevents: committing a CV, a key or a real person's address.

The commit tests use a real git repository and the real hook, because that is what must hold.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from outreach.guards.private_data import scan

ROOT = Path(__file__).parents[1]

# Built from pieces, so this file does not trip the guard it tests.
FAKE_KEY = "sk-" + "ant-api03-" + "x" * 40
REAL_LOOKING_EMAIL = "someone" + "@" + "gmail.com"
FAKE_PHONE = "+90" + " 555 000 00 00"


@pytest.fixture
def repo(tmp_path):
    guard = Path("src/outreach/guards/private_data.py")
    for file in (guard, Path(".githooks/pre-commit")):
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / file, tmp_path / file)
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "commit.gpgsign", "false")
    git(tmp_path, "config", "core.hooksPath", ".githooks")
    return tmp_path


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)


def commit(repo, name, content):
    (repo / name).write_text(content)
    git(repo, "add", "-f", name)
    return git(repo, "commit", "-m", "test")


def commit_count(repo):
    return len(git(repo, "log", "--oneline").stdout.splitlines())


def test_ordinary_commit_goes_through(repo):
    result = commit(repo, "notes.md", "Contact: jane@example.com\n")
    assert result.returncode == 0, result.stderr
    assert commit_count(repo) == 1


@pytest.mark.parametrize(
    ("name", "content", "rule"),
    [
        ("settings.py", f"KEY = '{FAKE_KEY}'", "Anthropic API key"),
        ("notes.txt", "GMAIL_APP_" + "PASSWORD=abcd efgh", "Gmail app password"),
        (".env", "ANYTHING=1", "environment file"),
        ("cv.pdf", "%PDF-1.7", "file type"),
        ("cv.txt", f"Reach me at {REAL_LOOKING_EMAIL}", "email address"),
        ("cv.md", f"Phone: {FAKE_PHONE}", "phone number"),
    ],
)
def test_private_data_is_not_committed(repo, name, content, rule):
    result = commit(repo, name, content)
    assert result.returncode != 0
    assert rule in result.stderr
    assert commit_count(repo) == 0


def test_the_staged_version_is_checked_not_the_file_on_disk(repo):
    (repo / "a.txt").write_text(FAKE_KEY)
    git(repo, "add", "a.txt")
    (repo / "a.txt").write_text("clean now")
    assert git(repo, "commit", "-m", "test").returncode != 0


def test_the_key_itself_is_not_printed(repo):
    result = commit(repo, "a.txt", FAKE_KEY)
    assert FAKE_KEY not in result.stdout + result.stderr


def test_ci_scan_finds_what_a_skipped_hook_let_through(repo):
    (repo / "a.txt").write_text(FAKE_KEY)
    git(repo, "add", "a.txt")
    assert git(repo, "commit", "--no-verify", "-m", "test").returncode == 0
    scan_all = ["python3", "src/outreach/guards/private_data.py", "--all"]
    assert subprocess.run(scan_all, cwd=repo, capture_output=True).returncode == 1


def test_reading_a_secret_from_the_environment_is_fine():
    assert scan("a.py", 'api_key = os.environ["ANTHROPIC_API_KEY"]') == []
