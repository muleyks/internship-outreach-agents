"""Where private data lives: outside the repository."""

from __future__ import annotations

import os
from pathlib import Path


class UnsafePrivateDir(RuntimeError):
    pass


def private_dir() -> Path:
    """Where the tool keeps its own data."""
    return _outside_git("OUTREACH_HOME", "~/.outreach")


def mails_dir() -> Path:
    """Where finished emails go as text files, in a folder that is easy to find."""
    return _outside_git("OUTREACH_MAILS", "~/Documents/outreach-mails")


def _outside_git(variable: str, default: str) -> Path:
    """Return the folder, creating it if needed. Refuse one inside a git repository."""
    path = Path(os.environ.get(variable, default)).expanduser().resolve()
    for folder in (path, *path.parents):
        if (folder / ".git").exists():
            raise UnsafePrivateDir(
                f"{path} is inside the git repository {folder}. "
                f"Set {variable} to a folder outside it."
            )
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path
