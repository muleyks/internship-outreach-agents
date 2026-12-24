"""Keep every source as it was read, in the private folder."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import ValidationError
from pypdf import PdfReader

from outreach.guards.private_data import EMAIL, PHONE
from outreach.models import Kind, Match, Profile, Research, SavedDraft, Source
from outreach.paths import mails_dir, private_dir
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
    path = folder / f"{_file_name(research.organisation)}.json"
    path.write_text(research.model_dump_json(indent=2), encoding="utf-8")
    # The old match points to claims by id, and the new research has other claims.
    (private_dir() / "matches" / path.name).unlink(missing_ok=True)
    return path


def load_research(organisation: str) -> Research | None:
    path = private_dir() / "research" / f"{_file_name(organisation)}.json"
    if not path.exists():
        return None
    return Research.model_validate_json(path.read_text(encoding="utf-8"))


def find_research(url: str) -> Research | None:
    """The saved research that started at this page, if any."""
    wanted = _page(url)
    for research in _all_research():
        if research.url and _page(research.url) == wanted:
            return research
        # Older files did not save where they started, so any page of the same site counts.
        if not research.url and wanted[0] in {_page(s.url)[0] for s in research.sources}:
            return research
    return None


def full_name(name: str) -> str:
    """The saved name that starts with these words, if there is exactly one."""
    wanted, names = _file_name(name), saved_names()
    for match in (
        [saved for saved in names if _file_name(saved) == wanted],
        [saved for saved in names if _file_name(saved).startswith(f"{wanted}-")],
    ):
        if len(match) == 1:
            return match[0]
    return name


def saved_names() -> list[str]:
    return [research.organisation for research in _all_research()]


def _all_research() -> list[Research]:
    files = sorted((private_dir() / "research").glob("*.json"))
    return [Research.model_validate_json(file.read_text(encoding="utf-8")) for file in files]


def _page(url: str) -> tuple[str, str, str]:
    """http or https, www or not, a slash at the end or not: the same page."""
    parts = urlsplit(url if "//" in url else f"https://{url}")
    return (parts.hostname or "").removeprefix("www."), parts.path.rstrip("/"), parts.query


def _file_name(organisation: str) -> str:
    return re.sub(r"\W+", "-", organisation.lower()).strip("-")


def save_cv(file: Path) -> Path:
    """Save the CV as text, without the contact details, which no step needs."""
    if file.suffix.lower() == ".pdf":
        text = "\n".join(page.extract_text() for page in PdfReader(file).pages)
    else:
        text = file.read_text(encoding="utf-8")
    text = PHONE.sub("[phone]", EMAIL.sub("[email]", text)).strip()
    if not text:
        raise ValueError(f"{file} has no text in it. It may be a scanned image.")
    path = private_dir() / "cv.txt"
    path.write_text(text, encoding="utf-8")
    return path


def load_cv() -> str | None:
    path = private_dir() / "cv.txt"
    return path.read_text(encoding="utf-8") if path.exists() else None


def save_match(organisation: str, match: Match) -> Path:
    folder = private_dir() / "matches"
    folder.mkdir(exist_ok=True)
    path = folder / f"{_file_name(organisation)}.json"
    path.write_text(match.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_match(organisation: str) -> Match | None:
    path = private_dir() / "matches" / f"{_file_name(organisation)}.json"
    return Match.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None


def save_profile(profile: Profile) -> Path:
    path = _profile_file(profile.kind)
    path.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
    return path


def _profile_file(kind: Kind) -> Path:
    return private_dir() / ("profile.json" if kind == "erasmus" else f"profile-{kind}.json")


def load_profile(kind: Kind = "erasmus") -> Profile | None:
    path = _profile_file(kind)
    if not path.exists():
        return None
    try:
        return Profile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError:  # saved by an older version
        return None


def load_examples(organisation: str, kind: Kind = "erasmus") -> list[str]:
    """Emails the user likes, for this kind of internship.

    The one to this organisation is left out, or it would be copied.
    """
    folder = private_dir() / "examples"
    files = sorted((folder if kind == "erasmus" else folder / kind).glob("*.txt"))
    return [
        file.read_text(encoding="utf-8") for file in files if file.stem != _file_name(organisation)
    ]


def save_draft(organisation: str, draft: SavedDraft) -> Path:
    folder = private_dir() / "drafts"
    folder.mkdir(exist_ok=True)
    path = folder / f"{_file_name(organisation)}.json"
    path.write_text(draft.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_draft(organisation: str) -> SavedDraft | None:
    path = private_dir() / "drafts" / f"{_file_name(organisation)}.json"
    if not path.exists():
        return None
    return SavedDraft.model_validate_json(path.read_text(encoding="utf-8"))


def export_mail(organisation: str, draft: SavedDraft) -> Path:
    """Save the email as a text file. An existing file may hold the user's edits, so it stays."""
    text = f"{draft.email.render()}\n"
    if not draft.passed:
        problems = "".join(f"- {problem}\n" for problem in draft.problems)
        text = f"DID NOT PASS THE CHECKS. Do not send it like this.\n{problems}\n{text}"
    name, number = _file_name(organisation), 1
    while True:
        path = mails_dir() / (f"{name}.txt" if number == 1 else f"{name}-{number}.txt")
        if not path.exists():
            path.write_text(text, encoding="utf-8")
            return path
        if path.read_text(encoding="utf-8") == text:
            return path
        number += 1
