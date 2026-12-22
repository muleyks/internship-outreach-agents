"""The fixed order of the steps.

Code decides what runs next, not a model. That keeps the flow testable, and it decides which data
each step sees: the researcher reads untrusted web pages, so it is never given the CV.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from outreach.models import Email, Match, Research, Review

MAX_REVISIONS = 2


class Researcher(Protocol):
    def research(self, url: str) -> Research: ...


class Matcher(Protocol):
    def match(self, research: Research, cv: str) -> Match: ...


class Writer(Protocol):
    def write(self, research: Research, match: Match, feedback: list[str]) -> Email: ...


class Auditor(Protocol):
    def audit(self, email: Email, research: Research, match: Match, cv: str) -> Review: ...


@dataclass(frozen=True)
class Agents:
    researcher: Researcher
    matcher: Matcher
    writer: Writer
    auditor: Auditor


@dataclass(frozen=True)
class Result:
    research: Research
    match: Match
    email: Email | None = None
    problems: tuple[str, ...] = ()


def run(url: str, cv: str, agents: Agents) -> Result:
    """Return an email that passed the audit, or the reason there is none."""
    research = agents.researcher.research(url)
    match = agents.matcher.match(research, cv)
    if match.decision == "skip":
        return Result(research, match)

    feedback: list[str] = []
    for _ in range(1 + MAX_REVISIONS):
        email = agents.writer.write(research, match, feedback)
        review = agents.auditor.audit(email, research, match, cv)
        if review.passed:
            return Result(research, match, email=email)
        feedback = review.problems

    # A rejected draft is not returned, so nobody can send it by accident.
    return Result(research, match, problems=tuple(feedback))
