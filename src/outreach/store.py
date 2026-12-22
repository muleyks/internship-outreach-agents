"""Keep every source as it was read, in the private folder."""

from __future__ import annotations

from pathlib import Path

from outreach.models import Research, Source
from outreach.paths import private_dir
from outreach.tools.fetch import source_id


def save_source(source: Source) -> Path:
    folder = private_dir() / "sources"
    folder.mkdir(exist_ok=True)
    path = folder / f"{source.id}.json"
    path.write_text(source.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_pasted(url: str) -> Source | None:
    """The text the user pasted for this page, if any."""
    path = private_dir() / "sources" / f"{source_id(url)}.json"
    if not path.exists():
        return None
    source = Source.model_validate_json(path.read_text(encoding="utf-8"))
    return source if source.origin == "pasted" else None


def save_research(research: Research) -> Path:
    folder = private_dir() / "research"
    folder.mkdir(exist_ok=True)
    name = "".join(c if c.isalnum() else "-" for c in research.organisation.lower())
    path = folder / f"{name}.json"
    path.write_text(research.model_dump_json(indent=2), encoding="utf-8")
    return path
