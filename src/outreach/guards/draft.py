"""Checks on a draft that need no judgement, so code does them instead of a model.

Each problem is a sentence that goes back to the writer.
"""

from __future__ import annotations

import re

from outreach.guards.quotes import missing_numbers
from outreach.models import PROFILE, Email, Match, Profile, Research

MAX_WORDS = 120
MAX_SUBJECT = 80

PLACEHOLDER = re.compile(r"[\[\]{}<>]|\b(?:TODO|TBD|XX+)\b|_{3,}|\.{3}|…")
ADDRESS = re.compile(r"https?://\S+|\S+@\S+|\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b\S*")
CLICHES = re.compile(
    r"\b(?:passionate|cutting[- ]edge|world[- ]class|innovative|groundbreaking|renowned|"
    r"esteemed|prestigious|excit(?:ed|ing)|thrilled|fascinat\w+|impress(?:ed|ive)|inspir\w+|"
    r"admire\w*|dream|honou?red|perfect fit|great fit|ideal candidate|"
    r"i am writing to|i'm writing to|hope this (?:e-?mail )?finds you|valuable experience)\b",
    re.IGNORECASE,
)


def draft_problems(email: Email, research: Research, match: Match, profile: Profile) -> list[str]:
    quotes = {item.id: item.quote for item in (*research.claims, *match.cv_facts)}
    fixed = {profile.intro, profile.question, profile.attachment}
    problems = []

    words = len(email.body.split())
    if words > MAX_WORDS:
        problems.append(f"The email has {words} words. The limit is {MAX_WORDS}.")
    if len(email.subject) > MAX_SUBJECT or "\n" in email.subject:
        problems.append(f"The subject must be one line of at most {MAX_SUBJECT} characters.")

    used = {name for sentence in email.sentences for name in sentence.evidence}
    if match.claim_id not in used:
        problems.append(f"No sentence uses {match.claim_id}, the work this email is about.")
    if not used & {fact.id for fact in match.cv_facts}:
        problems.append("No sentence uses a CV fact as proof.")

    for sentence in email.sentences:
        if sentence.text in fixed and sentence.evidence == [PROFILE]:
            continue  # the user wrote it
        evidence = " ".join(quotes.get(name, "") for name in sentence.evidence)
        for problem in _sentence_problems(sentence.text, evidence):
            problems.append(f'"{sentence.text}": {problem}')
        if not sentence.evidence or not set(sentence.evidence) <= set(quotes):
            problems.append(f'"{sentence.text}": it needs the id of a claim or CV fact behind it.')

    everything = " ".join([*quotes.values(), profile.subject, research.organisation])
    for text in (email.subject, email.greeting):
        problems.extend(f'"{text}": {problem}' for problem in _sentence_problems(text, everything))
    return problems


def _sentence_problems(text: str, evidence: str) -> list[str]:
    problems = []
    if match := PLACEHOLDER.search(text):
        problems.append(f"it contains a placeholder ({match[0]}).")
    if match := CLICHES.search(text.replace("’", "'")):
        problems.append(f'it uses the stock phrase "{match[0]}".')
    if numbers := missing_numbers(text, evidence):
        problems.append(f"its evidence does not contain {', '.join(numbers)}.")
    # A page could try to get its own link into an email that carries the user's name.
    for address in ADDRESS.findall(text):
        if address.rstrip(".,;)") not in evidence:
            problems.append(f"its evidence does not contain the address {address}.")
    if "—" in text:
        problems.append("it uses a long dash.")
    if "?" in text:
        problems.append("the email already ends with a question.")
    return problems
