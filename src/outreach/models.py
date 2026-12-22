"""The data that agents hand to each other.

Agents exchange these typed objects instead of free text, so code can check every hand-over.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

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
    """The link between one of their problems and one real experience, or a reason not to write.

    "ask" means the link is real but not strong, so the user decides.
    """

    decision: Literal["write", "ask", "skip"]
    reason: str = Field(min_length=1)
    claim_id: str | None = None
    cv_fact: CvFact | None = None

    @model_validator(mode="after")
    def writing_needs_both_sides(self) -> Match:
        if self.decision != "skip" and not (self.claim_id and self.cv_fact):
            raise ValueError(f"a '{self.decision}' decision needs both a claim and a CV fact")
        return self


class Sentence(Strict):
    """A sentence of the email and the ids of the claims or CV facts behind it.

    A sentence that states no fact, such as the closing question, has no evidence.
    """

    text: str = Field(min_length=1)
    evidence: list[str] = []


class Email(Strict):
    subject: str
    greeting: str
    sentences: list[Sentence]
    closing: str

    def render(self) -> str:
        body = " ".join(sentence.text for sentence in self.sentences)
        return f"Subject: {self.subject}\n\n{self.greeting}\n\n{body}\n\n{self.closing}"


class Review(Strict):
    """The auditor's verdict. An empty list of problems means the email passed."""

    problems: list[str] = []

    @property
    def passed(self) -> bool:
        return not self.problems
