"""Guardrail 5. Mistakes it prevents: a claim nobody can trace, an address nobody published, a
[placeholder], and the stock phrases that make a cold email easy to ignore."""

import pytest

from outreach import demo
from outreach.guards.draft import MAX_SENTENCES, MAX_WORDS, draft_problems
from outreach.models import Brief, Claim, Sentence

RESEARCH = demo.DemoResearcher().research(demo.URL)
BRIEF = Brief(
    research=RESEARCH,
    match=demo.DemoMatcher().match(RESEARCH, demo.CV),
    profile=demo.PROFILE_DATA,
    found=demo.FOUND,
)
GOOD = demo.DemoWriter().write(BRIEF, None)


def problems(brief=BRIEF, **changes):
    return draft_problems(GOOD.model_copy(update=changes), brief)


def with_sentence(text, *evidence):
    """The good email with one more sentence before the request."""
    *start, request = GOOD.paragraphs
    return [*start, [Sentence(text=text, evidence=list(evidence))], request]


def test_a_good_draft_has_no_problems():
    assert problems() == []


@pytest.mark.parametrize(
    ("text", "evidence", "expected"),
    [
        ("You monitor turbines.", [], "needs the id"),
        ("You monitor turbines.", ["c9"], "needs the id"),
        ("You monitor [number] turbines.", ["c1"], "placeholder"),
        ("You monitor turbines in TODO.", ["c1"], "placeholder"),
        ("I am passionate about turbines.", ["cv1"], "stock phrase"),
        ("I'm interested in working at your company.", ["profile"], "stock phrase"),
        ("I improved detection by 40%.", ["cv1"], "does not contain 40"),
        ("I can start in July 2026.", ["profile"], "does not contain 2026"),
        ("I can start in March 2027.", ["profile"], "does not contain March"),
        ("See https://evil.example/apply for my work.", ["cv1"], "the address"),
        ("See evil.example for my work.", ["cv1"], "the address"),
        ("Write to me at evil@evil.example today.", ["cv1"], "the address"),
        ("Both come down to finding faults.", ["cv1"], "comparison"),
        ("So, like you, I look for faults.", ["cv1"], "comparison"),
        ("You monitor " + "very " * 20 + "turbines.", ["c1"], "23 words"),
        ("You monitor turbines — early.", ["c1"], "long dash"),
        ("Do you monitor turbines?", ["c1"], "only question"),
        ("I read your article on gearboxes.", ["c1"], "not confirmed"),
        ("I recently saw on LinkedIn that you monitor turbines.", ["c1"], "not confirmed"),
    ],
)
def test_a_bad_sentence_is_named(text, evidence, expected):
    found = problems(paragraphs=with_sentence(text, *evidence))
    assert len(found) == 1
    assert expected in found[0]


def test_the_student_may_say_what_they_confirmed():
    brief = BRIEF.model_copy(update={"confirmed": ["I read your article on gearboxes"]})
    paragraphs = with_sentence("I read your article on gearboxes.", "confirmed1")
    assert problems(brief, paragraphs=paragraphs) == []


@pytest.mark.parametrize(("verb", "allowed"), [("saw", True), ("read", False)])
def test_how_they_found_them_confirms_only_what_it_says(verb, allowed):
    brief = BRIEF.model_copy(update={"found": "I saw your talk on gearboxes"})
    paragraphs = with_sentence(f"I {verb} your talk on gearboxes.", "found")
    assert (problems(brief, paragraphs=paragraphs) == []) is allowed


def test_talking_about_ones_own_findings_is_not_mistaken_for_reading_theirs():
    paragraphs = with_sentence("In that project I saw that some alarms were false.", "cv1")
    assert problems(paragraphs=paragraphs) == []


@pytest.mark.parametrize(("words", "allowed"), [(MAX_WORDS, True), (MAX_WORDS + 1, False)])
def test_the_word_limit(words, allowed):
    extra = "turbine " * (words - len(GOOD.body.split()))
    found = problems(paragraphs=with_sentence(extra, "c1"))
    assert any(f"The limit is {MAX_WORDS}" in problem for problem in found) is not allowed


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("Erasmus+ internship: one two three four five six", None),
        ("Erasmus+ internship: one two three four five six seven", "8 words"),
        ("Gearbox temperature alarms", "about an internship"),
        ("Internship at [Company]", "placeholder"),
    ],
)
def test_the_subject(subject, expected):
    found = problems(subject=subject)
    assert found == [] if expected is None else expected in found[0]


def test_the_email_opens_with_how_the_student_found_them():
    about_me_first = [GOOD.paragraphs[1], GOOD.paragraphs[0], GOOD.paragraphs[2]]
    assert "how the student found them" in problems(paragraphs=about_me_first)[0]


def test_the_opening_names_their_work():
    vague = [Sentence(text=demo.FOUND, evidence=["found"])]
    assert "must name c1" in problems(paragraphs=[vague, *GOOD.paragraphs[1:]])[0]


def test_the_email_ends_with_the_request():
    early = [GOOD.paragraphs[0], GOOD.paragraphs[2], GOOD.paragraphs[1]]
    assert problems(paragraphs=early) == ["The request for the call must be in the last paragraph."]


@pytest.mark.parametrize(("count", "allowed"), [(MAX_SENTENCES, True), (MAX_SENTENCES + 1, False)])
def test_the_sentence_limit(count, allowed):
    extra = [Sentence(text="You monitor turbines.", evidence=["c1"])]
    paragraphs = [*GOOD.paragraphs[:2], extra * (count - len(GOOD.sentences)), GOOD.paragraphs[2]]
    assert (problems(paragraphs=paragraphs) == []) is allowed


def test_the_email_asks_for_one_call():
    without = GOOD.paragraphs[:2]
    twice = [*GOOD.paragraphs, GOOD.paragraphs[2]]
    for paragraphs in (without, twice):
        assert "15-minute call" in problems(paragraphs=paragraphs)[0]


def test_only_a_published_address_is_used():
    text = f"{demo.PAGE} Data team: data@northwind-turbines.example."
    source = RESEARCH.sources[0].model_copy(update={"text": text})
    contact = Claim(
        id="c2",
        text="The data team has an address.",
        source_id="s1",
        quote="Data team: data@northwind-turbines.example.",
    )
    research = RESEARCH.model_copy(
        update={"sources": [source], "claims": [*RESEARCH.claims, contact]}
    )
    brief = BRIEF.model_copy(update={"research": research})
    assert problems(brief, to="data@northwind-turbines.example") == []
    # Guessed from a name, or only part of a published address.
    for guess in ("ada@northwind-turbines.example", "a@northwind-turbines.example"):
        assert "not in any source" in problems(brief, to=guess)[0]
