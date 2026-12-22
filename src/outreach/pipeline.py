"""The fixed order of the steps.

Code decides what runs next, not a model. That keeps the flow testable, and it decides which data
each step sees: the researcher reads untrusted web pages, so it is never given the CV.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from outreach.guards.draft import draft_problems
from outreach.guards.quotes import quote_problem
from outreach.models import Email, Match, Profile, Research, Review

MAX_REVISIONS = 2


@dataclass(frozen=True)
class Revision:
    """A rejected draft and what is wrong with it."""

    email: Email
    problems: list[str]


class Researcher(Protocol):
    def research(self, url: str) -> Research: ...


class Matcher(Protocol):
    def match(self, research: Research, cv: str) -> Match: ...


class Writer(Protocol):
    def write(self, research: Research, match: Match, revision: Revision | None) -> Email: ...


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


def run(url: str, cv: str, profile: Profile, agents: Agents) -> Result:
    """Return an email that passed the audit, or the reason there is none."""
    research = agents.researcher.research(url)
    match = agents.matcher.match(research, cv)
    return write_email(research, match, cv, profile, agents.writer, agents.auditor)


def write_email(
    research: Research, match: Match, cv: str, profile: Profile, writer: Writer, auditor: Auditor
) -> Result:
    if match.decision == "skip":
        return Result(research, match)
    _check_match(match, research, cv)

    revision = None
    for _ in range(1 + MAX_REVISIONS):
        email = writer.write(research, match, revision)
        # The checks in code are free, so the auditor only sees drafts that passed them.
        problems = draft_problems(email, research, match, profile)
        problems = problems or auditor.audit(email, research, match, cv).problems
        if not problems:
            return Result(research, match, email=email)
        revision = Revision(email, problems)

    # A rejected draft is not returned, so nobody can send it by accident.
    return Result(research, match, problems=tuple(problems))


def _check_match(match: Match, research: Research, cv: str) -> None:
    """Whatever the matcher is, the writer only gets a link whose two sides really exist."""
    if match.claim_id not in {claim.id for claim in research.claims}:
        raise ValueError(f"the match points to unknown claim {match.claim_id}")
    for fact in match.cv_facts:
        if problem := quote_problem(fact.quote, cv):
            raise ValueError(f"the match's CV fact: {problem}")
