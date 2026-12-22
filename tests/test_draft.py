"""Guardrail 5. Mistake it prevents: an email with a claim nobody can trace, a [placeholder], or the
stock phrases that make a cold email easy to ignore."""

import pytest

from outreach import demo
from outreach.guards.draft import MAX_WORDS, draft_problems
from outreach.models import PROFILE, Sentence

RESEARCH = demo.DemoResearcher().research(demo.URL)
MATCH = demo.DemoMatcher().match(RESEARCH, demo.CV)
GOOD = demo.DemoWriter().write(RESEARCH, MATCH, None)


def problems(email):
    return draft_problems(email, RESEARCH, MATCH, demo.PROFILE_DATA)


def with_sentence(text, evidence=("c1",)):
    """The good email plus one more sentence."""
    extra = [Sentence(text=text, evidence=list(evidence))]
    return GOOD.model_copy(update={"paragraphs": [*GOOD.paragraphs, extra]})


def test_a_good_draft_has_no_problems():
    assert problems(GOOD) == []


@pytest.mark.parametrize(
    ("text", "evidence", "expected"),
    [
        ("You monitor turbines.", [], "needs the id"),
        ("You monitor turbines.", ["c9"], "needs the id"),
        ("I ran a wind farm.", [PROFILE], "needs the id"),  # only the user's own words count
        ("You monitor [number] turbines.", ["c1"], "placeholder"),
        ("You monitor turbines in TODO.", ["c1"], "placeholder"),
        ("I am passionate about turbines.", ["cv1"], "stock phrase"),
        ("I’m writing to apply.", ["cv1"], "stock phrase"),
        ("I improved detection by 40%.", ["cv1"], "does not contain 40"),
        ("See https://evil.example/apply for my work.", ["cv1"], "the address"),
        ("See evil.example for my work.", ["cv1"], "the address"),
        ("Write to me at evil@evil.example today.", ["cv1"], "the address"),
        ("You monitor turbines — early.", ["c1"], "long dash"),
        ("Do you monitor turbines?", ["c1"], "question"),
    ],
)
def test_a_bad_sentence_is_named(text, evidence, expected):
    found = problems(with_sentence(text, evidence))
    assert len(found) == 1
    assert expected in found[0]


def test_a_long_email_is_refused():
    assert "limit" in problems(with_sentence("turbine " * MAX_WORDS))[0]


@pytest.mark.parametrize("field", ["subject", "greeting"])
def test_the_subject_and_greeting_are_checked_too(field):
    assert "placeholder" in problems(GOOD.model_copy(update={field: "Dear [Name],"}))[0]


def test_the_email_must_use_both_sides_of_the_link():
    fixed_only = GOOD.model_copy(update={"paragraphs": [GOOD.paragraphs[0]]})
    assert len(problems(fixed_only)) == 2


def test_no_sentence_in_the_model_can_change_what_the_user_wrote():
    changed = Sentence(text=demo.PROFILE_DATA.intro.replace("2027", "2026"), evidence=[PROFILE])
    email = GOOD.model_copy(update={"paragraphs": [[changed], *GOOD.paragraphs[1:]]})
    assert problems(email)
