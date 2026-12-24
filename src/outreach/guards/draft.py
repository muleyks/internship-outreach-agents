"""Checks on a draft that need no judgement, so code does them instead of a model.

Each problem is a sentence that goes back to the writer.
"""

from __future__ import annotations

import re

from outreach.guards.quotes import missing_numbers
from outreach.models import Brief, Email, Research

MAX_WORDS = 300
MAX_SUBJECT_WORDS = 8
MAX_SENTENCES = 10
MAX_SENTENCE_WORDS = {"en": 22, "tr": 18}  # Turkish says the same in fewer words
SUBJECT_WORD = {"en": "intern", "tr": "staj"}

PLACEHOLDER = re.compile(r"[\[\]{}<>]|\b(?:TODO|TBD|XX+)\b|_{3,}|\.{3}|…")
ADDRESS = re.compile(r"https?://\S+|\S+@\S+|\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b\S*")
MONTHS = {
    name: number
    for names in (
        "January February March April May June July August September October November December",
        "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık",
    )
    for number, name in enumerate(names.split(), 1)
}
MONTH = re.compile(rf"\b(?:{'|'.join(MONTHS)})\b")
STOCK_PHRASES = re.compile(
    r"\b(?:passionate|cutting[- ]edge|world[- ]class|innovative|groundbreaking|renowned|"
    r"esteemed|prestigious|excit(?:ed|ing)|thrilled|fascinat\w+|impress(?:ed|ive)|inspir\w+|"
    r"admire\w*|dream|honou?red|perfect fit|great fit|ideal candidate|"
    r"i am writing to|i'm writing to|hope this (?:e-?mail )?finds you|valuable experience|"
    r"interested in (?:working|interning|joining|an internship)|"
    r"(?:work|intern) (?:at|for) your (?:company|organi[sz]ation)|"
    r"tutku\w*|heyecan\w*|yenilikçi\w*|vizyoner\w*|saygın|prestijli|hayran\w*|ilham\w*|"
    r"değerli (?:şirket|firma|kurum)\w*|bünyeniz\w*|ailenizin|parçası olmak|"
    r"kendimi geliştir\w*|ilgiyle takip\w*)\b",
    re.IGNORECASE,
)
# Phrases that announce a comparison. They turned up where the link was forced.
FORCED_LINK = re.compile(
    r"\bboth (?:come|comes|boil) down to\b|\bthe link is\b|\bin the same way\b|"
    r"\b(?:just )?like you,|\bsimilarly\b|"
    r"\btıpkı sizin\b|\bsizin gibi\b|\bikisi(?:nin)? de\b|\bortak nokta\w*|\baynı şekilde\b",
    re.IGNORECASE,
)
# "I read your article": only the user knows whether that is true.
SAYS_THEY_SAW_IT = re.compile(
    r"\bI\b[^.?!]{0,30}\b(read|saw|seen|watched|came across|noticed|enjoyed|follow(?:ed|ing)?)\b"
    r"[^.?!]{0,60}\byour?\b"
)
# The same in Turkish, where "your" is an ending: "yazınızı okudum".
SAYS_THEY_SAW_IT_TR = re.compile(
    r"\b(?:sizi\w*|\w+n[ıiuü]z\w*)\b[^.?!]{0,60}"
    r"\b(okudum|gördüm|izledim|inceledim|dinledim|rastladım|takip ediyorum)\b",
    re.IGNORECASE,
)


def draft_problems(email: Email, brief: Brief) -> list[str]:
    evidence = brief.evidence
    problems = []

    words = len(email.body.split())
    if words > MAX_WORDS:
        problems.append(f"The email has {words} words. The limit is {MAX_WORDS}.")
    if len(email.sentences) > MAX_SENTENCES:
        problems.append(
            f"The email has {len(email.sentences)} sentences. The limit is {MAX_SENTENCES}."
        )
    if len(email.subject.split()) > MAX_SUBJECT_WORDS or "\n" in email.subject:
        problems.append(f"The subject must be one line of at most {MAX_SUBJECT_WORDS} words.")
    language = brief.profile.language
    if SUBJECT_WORD[language] not in email.subject.lower():
        problems.append("The subject must show that this is about an internship.")
    if email.to and not _is_published(email.to, brief.research):
        problems.append(
            f"The address {email.to} is not in any source. Use a published one or null."
        )

    if brief.profile.kind != "erasmus" and "erasmus" in f"{email.subject} {email.body}".lower():
        problems.append("The email must not mention Erasmus. This is another internship.")

    opening = email.paragraphs[0] if email.paragraphs else []
    if not opening or "found" not in opening[0].evidence:
        problems.append("The first sentence must say how the student found them (found).")
    if not any(brief.match.claim_id in sentence.evidence for sentence in opening):
        problems.append(
            f"The first paragraph must name {brief.match.claim_id}, the work you write about."
        )
    used = {name for sentence in email.sentences for name in sentence.evidence}
    if not used & {fact.id for fact in brief.match.cv_facts}:
        problems.append("No sentence uses a CV fact as proof.")
    if "profile" not in used:
        problems.append("No sentence says who the student is (profile).")
    asks = [sentence for sentence in email.sentences if "ask" in sentence.evidence]
    if len(asks) != 1 or "15" not in asks[0].text:
        problems.append("Exactly one sentence must ask for the 15-minute call (ask).")
    elif asks[0] not in email.paragraphs[-1]:
        problems.append("The request for the call must be in the last paragraph.")

    for sentence in email.sentences:
        behind = " ".join(evidence.get(name, "") for name in sentence.evidence)
        found = _sentence_problems(sentence.text, behind)
        if not sentence.evidence or not set(sentence.evidence) <= set(evidence):
            found.append("it needs the id of the evidence behind it.")
        if (length := len(sentence.text.split())) > (limit := MAX_SENTENCE_WORDS[language]):
            found.append(f"it has {length} words. Split it, {limit} is the limit.")
        if match := FORCED_LINK.search(sentence.text):
            found.append(f'it argues a comparison ("{match[0]}"). Say what you did and stop.')
        if "?" in sentence.text and sentence not in asks:
            found.append("the only question in the email is the one that asks for the call.")
        said = SAYS_THEY_SAW_IT.search(sentence.text) or SAYS_THEY_SAW_IT_TR.search(sentence.text)
        if said and not _is_confirmed(said[1], sentence.evidence, brief):
            found.append("the student has not confirmed having read or seen this.")
        problems.extend(f'"{sentence.text}": {problem}' for problem in found)

    everything = " ".join([*evidence.values(), brief.research.organisation])
    for text in (email.subject, email.greeting):
        problems.extend(f'"{text}": {problem}' for problem in _sentence_problems(text, everything))
    return problems


def _is_confirmed(verb: str, names: list[str], brief: Brief) -> bool:
    """How they found the organisation counts only if the user used the same word for it."""
    if any(name.startswith("confirmed") for name in names):
        return True
    return "found" in names and verb in brief.found


def _is_published(address: str, research: Research) -> bool:
    """The researcher has to have recorded it, so the user can see where it comes from."""
    words = " ".join(claim.quote for claim in research.claims).split()
    return "@" in address and address in {word.strip("().,;:<>") for word in words}


def _sentence_problems(text: str, evidence: str) -> list[str]:
    problems = []
    if match := PLACEHOLDER.search(text):
        problems.append(f"it contains a placeholder ({match[0]}).")
    if match := STOCK_PHRASES.search(text.replace("’", "'")):
        problems.append(f'it uses the stock phrase "{match[0]}".')
    known = {MONTHS[name] for name in MONTH.findall(evidence)}
    months = {name for name in MONTH.findall(text) if MONTHS[name] not in known}
    if missing := [*missing_numbers(text, evidence), *sorted(months)]:
        problems.append(f"its evidence does not contain {', '.join(missing)}.")
    # A page could try to get its own link into an email that carries the user's name.
    for address in ADDRESS.findall(text):
        if address.rstrip(".,;)") not in evidence:
            problems.append(f"its evidence does not contain the address {address}.")
    if "—" in text:
        problems.append("it uses a long dash.")
    return problems
