"""Keep every source as it was read, in the private folder."""

from __future__ import annotations

from pathlib import Path

from outreach.models import Source
from outreach.paths import private_dir


def save_source(source: Source) -> Path:
    folder = private_dir() / "sources"
    folder.mkdir(exist_ok=True)
    path = folder / f"{source.id}.json"
    path.write_text(source.model_dump_json(indent=2), encoding="utf-8")
    return path
