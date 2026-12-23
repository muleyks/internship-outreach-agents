"""Stop private data from entering the repository.

Runs in two places: the pre-commit hook checks what is about to be committed, and CI checks every
tracked file. It uses only the standard library, so the hook works without a virtual environment.

    python src/outreach/guards/private_data.py --staged
    python src/outreach/guards/private_data.py --all
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import PurePosixPath

BLOCKED_SUFFIXES = {".pdf", ".doc", ".docx", ".odt", ".eml", ".db", ".sqlite", ".sqlite3"}
BLOCKED_SUFFIXES |= {".pem", ".key", ".p12"}

SECRETS = {
    "Anthropic API key": re.compile(r"sk-ant-[\w-]{16,}"),
    "GitHub token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}"),
    "AWS key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Google API key": re.compile(r"\bAIza[\w-]{35}"),
    "Gmail app password": re.compile(r"GMAIL_APP_PASSWORD\s*=\s*[\"']?[a-z]{4}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "hard-coded secret": re.compile(
        r"""(?ix) \b[\w-]*(?:password|passwd|secret|api_?key|token)\b
            ["']? \s* [:=] \s* ["'] [^"'\s$<{][^"']{7,} ["']"""
    ),
}
EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
PHONE = re.compile(r"(?<![\w.])\+\d[\d ().-]{8,}\d")

# Reserved for documentation (RFC 2606), plus addresses that belong to tools, not people.
SAFE_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "users.noreply.github.com"}
SAFE_EMAILS = {"git@github.com", "noreply@anthropic.com"}


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str

    def __str__(self) -> str:
        # The matched text is left out: printing a key would copy it into terminal and CI logs.
        return f"{self.path}:{self.line}: {self.rule}"


def scan(path: str, content: str) -> list[Finding]:
    name = PurePosixPath(path).name.lower()
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return [Finding(path, 0, "environment file")]
    if PurePosixPath(name).suffix in BLOCKED_SUFFIXES:
        return [Finding(path, 0, "file type that usually holds private data")]

    findings = []
    for number, line in enumerate(content.splitlines(), start=1):
        for rule, pattern in SECRETS.items():
            if pattern.search(line):
                findings.append(Finding(path, number, rule))
        for match in EMAIL.finditer(line):
            address, domain = match[0].lower(), match[1].lower()
            is_example = domain in SAFE_EMAIL_DOMAINS or domain.endswith(".example")
            if not is_example and address not in SAFE_EMAILS:
                findings.append(Finding(path, number, "real-looking email address"))
        if PHONE.search(line):
            findings.append(Finding(path, number, "phone number"))
    return findings


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def _paths(*args: str) -> list[str]:
    return [path for path in _git(*args).decode().split("\0") if path]


def scan_repository(staged_only: bool) -> list[Finding]:
    if staged_only:
        paths = _paths("diff", "--cached", "--name-only", "--diff-filter=d", "-z")
    else:
        paths = _paths("ls-files", "-z")
    findings = []
    for path in paths:
        # ":path" is the staged version. The file on disk may already look different.
        content = _git("show", f":{path}").decode(errors="replace")
        findings.extend(scan(path, content))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Look for private data in this repository.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true", help="only what is about to be committed")
    mode.add_argument("--all", action="store_true", help="every tracked file")
    findings = scan_repository(staged_only=parser.parse_args(argv).staged)
    if not findings:
        return 0
    print("Blocked: this looks like private data.", file=sys.stderr)
    for finding in findings:
        print(f"  {finding}", file=sys.stderr)
    print("Move it to ~/.outreach or use made-up data.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
