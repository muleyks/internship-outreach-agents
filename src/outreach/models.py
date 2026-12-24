"""The data that agents hand to each other.

Agents exchange these typed objects instead of free text, so code can check every hand-over.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from outreach.guards.quotes import quote_problem


class Strict(BaseModel):
    """Unknown fields are errors, so a model cannot smuggle extra data into a hand-over."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(Strict):
    """A page exactly as it was read. Later checks compare quotes against `text`."""

    id: str
    url: str
    fetched_at: datetime
    text: str
    origin: Literal["fetched", "pasted"] = "fetched"
    links: list[str] = []


class Claim(Strict):
    """One statement about the organisation, with the words that support it."""

    id: str
    text: str
    source_id: str
    quote: str = Field(min_length=1)


class CvFact(Strict):
    """One statement about the applicant, with the words from the CV that support it."""

    id: str
    text: str
    quote: str = Field(min_length=1)


class Research(Strict):
    organisation: str
    sources: list[Source]
    claims: list[Claim]
    notes: list[str] = []  # what could not be read, for the user
    url: str = ""  # where the research started, empty in files from older versions

    @property
    def short_name(self) -> str:
        """ "Frequenz" for "Frequenz Energy GmbH", if the web address is frequenz.com."""
        host = urlsplit(self.url or self.sources[0].url).hostname or ""
        label = host.removeprefix("www.").rsplit(".", 1)[0]
        if self.organisation.lower() == host.removeprefix("www."):
            return label.capitalize()
        words = self.organisation.split()
        for count in range(1, len(words)):
            if re.sub(r"\W", "", "".join(words[:count])).lower() == re.sub(r"\W", "", label):
                return " ".join(words[:count])
        return self.organisation

    @model_validator(mode="after")
    def every_claim_is_quoted_from_its_source(self) -> Research:
        texts = {source.id: source.text for source in self.sources}
        for claim in self.claims:
            if claim.source_id not in texts:
                raise ValueError(f"claim {claim.id} points to unknown source {claim.source_id}")
            if problem := quote_problem(claim.quote, texts[claim.source_id]):
                raise ValueError(f"claim {claim.id}: {problem}")
        return self


class Match(Strict):
    """The link between one of their problems and one real experience, or a reason not to write."""

    decision: Literal["write", "skip"]
    reason: str = Field(min_length=1)
    claim_id: str | None = None
    cv_facts: list[CvFact] = Field(default=[], max_length=2)
    to_learn: str = ""  # what the student wants to learn there
    form: str | None = None  # the page that says they accept only a form

    @model_validator(mode="after")
    def writing_needs_both_sides(self) -> Match:
        if self.decision == "write" and not (self.claim_id and self.cv_facts):
            raise ValueError("a 'write' decision needs both a claim and a CV fact")
        return self


Kind = Literal["erasmus", "summer"]
Language = Literal["en", "tr"]

# What every email asks for, and nothing more.
ASKS: dict[tuple[Kind, Language], str] = {
    ("erasmus", "en"): "a 15-minute call about an Erasmus+ internship",
    ("erasmus", "tr"): "Erasmus+ stajı hakkında 15 dakikalık bir görüşme",
    ("summer", "en"): "a 15-minute call about a mandatory summer internship",
    ("summer", "tr"): "zorunlu yaz stajı hakkında 15 dakikalık bir görüşme",
}


class Profile(Strict):
    """What the user says about themselves. Emails may not go beyond it."""

    kind: Kind = "erasmus"
    language: Language = "en"  # of the email

    name: str
    about: str  # who you are, what you are looking for and when

    @property
    def internship(self) -> str:
        """For the prompts, which are in English whatever the email is in."""
        return ASKS[self.kind, "en"].removeprefix("a 15-minute call about ")

    @model_validator(mode="after")
    def the_two_kinds_are_not_mixed(self) -> Profile:
        if self.kind != "erasmus" and "erasmus" in self.about.lower():
            raise ValueError("Leave Erasmus out of the profile for the summer internship.")
        return self


class Brief(Strict):
    """Everything an email may be based on."""

    research: Research
    match: Match
    profile: Profile
    found: str = Field(min_length=1)  # how the user says they found the organisation
    confirmed: list[str] = []  # what the user says they really read or saw

    @property
    def evidence(self) -> dict[str, str]:
        """The words behind each id that a sentence can point to."""
        items = (*self.research.claims, *self.match.cv_facts)
        return {
            **{item.id: item.quote for item in items},
            **{f"confirmed{number}": text for number, text in enumerate(self.confirmed, 1)},
            "found": self.found,
            "profile": self.profile.about,
            "ask": ASKS[self.profile.kind, self.profile.language],
        }


class Sentence(Strict):
    """A sentence of the email and the ids of the evidence behind it."""

    text: str
    evidence: list[str] = []


class Email(Strict):
    to: str | None  # None if the organisation publishes no address
    form: str | None = None  # set if they accept only a form, which the user fills in
    subject: str
    greeting: str
    paragraphs: list[list[Sentence]]
    closing: str

    @property
    def sentences(self) -> list[Sentence]:
        return [sentence for paragraph in self.paragraphs for sentence in paragraph]

    @property
    def body(self) -> str:
        return "\n\n".join(" ".join(s.text for s in paragraph) for paragraph in self.paragraphs)

    def render(self) -> str:
        to = f"To: {self.to or '(no published address found, look for a form on their site)'}"
        if self.form:
            to = f"For the form, see: {self.form}"
        return f"{to}\nSubject: {self.subject}\n\n{self.greeting}\n\n{self.body}\n\n{self.closing}"


class Review(Strict):
    """The auditor's verdict. Problems stop the email, warnings are only shown to the user."""

    problems: list[str] = []
    warnings: list[str] = []

    @property
    def passed(self) -> bool:
        return not self.problems


class SavedDraft(Strict):
    """A draft with everything the user needs to judge it later, without paying again."""

    email: Email
    passed: bool
    problems: list[str]
    warnings: list[str]
    evidence: dict[str, str]
