"""Where private data lives: outside the repository."""

from __future__ import annotations

import os
from pathlib import Path


class UnsafePrivateDir(RuntimeError):
    pass


def private_dir() -> Path:
    """Return the private folder, creating it if needed. Refuse one inside a git repository."""
    path = Path(os.environ.get("OUTREACH_HOME", "~/.outreach")).expanduser().resolve()
    for folder in (path, *path.parents):
        if (folder / ".git").exists():
            raise UnsafePrivateDir(
                f"{path} is inside the git repository {folder}. "
                "Set OUTREACH_HOME to a folder outside it."
            )
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path
