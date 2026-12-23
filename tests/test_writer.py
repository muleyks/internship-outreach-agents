import json

import pytest
from fakes import FakeClient, reply

from outreach import cli, demo
from outreach.agents.writer import ClaudeWriter
from outreach.llm import Budget, Llm
from outreach.models import Brief, Claim
from outreach.paths import private_dir
from outreach.pipeline import write_email
from outreach.store import load_examples, load_match, load_profile, save_match

RESEARCH = demo.DemoResearcher().research(demo.URL)
MATCH = demo.DemoMatcher().match(RESEARCH, demo.CV)
BRIEF = Brief(research=RESEARCH, match=MATCH, profile=demo.PROFILE_DATA)
GOOD = demo.DemoWriter().write(BRIEF, None)
DRAFT = {
    "to": None,
    "recipient": None,
    "subject": GOOD.subject,
    "paragraphs": [
        {"sentences": [sentence.model_dump() for sentence in paragraph]}
        for paragraph in GOOD.paragraphs
    ],
}
BAD = {**DRAFT, "subject": "Innovative internship"}


def write(*drafts, brief=BRIEF):
    client = FakeClient([reply(draft) for draft in drafts])
    writer = ClaudeWriter(Llm(client, Budget()), [])
    return write_email(brief, demo.CV, writer, demo.DemoAuditor()), client


def sent(client, number):
    return json.loads(client.requests[number]["messages"][0]["content"])


def test_the_draft_becomes_an_email_signed_by_the_user():
    result, _ = write(DRAFT)
    assert result.email == GOOD


def test_a_rejected_draft_comes_back_with_its_problems():
    result, client = write(BAD, DRAFT)
    assert result.email == GOOD
    assert "Innovative" in sent(client, 1)["problems"][0]
    assert sent(client, 1)["rejected_draft"]["subject"] == "Innovative internship"


def test_the_writer_gets_the_chosen_facts_but_not_the_cv():
    _, client = write(DRAFT)
    assert sent(client, 0)["evidence"]["cv1"] == MATCH.cv_facts[0].quote
    assert demo.CV not in str(client.requests)


@pytest.mark.parametrize(
    ("recipient", "greeting"),
    [("Ada", "Dear Ada,"), ("Bob", "Dear Northwind Turbines team,"), (None, "Dear Northwind")],
)
def test_only_a_person_named_in_a_source_is_greeted(recipient, greeting):
    page = f"{demo.PAGE} Ada Example, Head of Data Science"
    source = RESEARCH.sources[0].model_copy(update={"text": page})
    person = Claim(
        id="c2", text="Ada leads data.", source_id="s1", quote="Ada Example, Head of Data Science"
    )
    research = RESEARCH.model_copy(
        update={"sources": [source], "claims": [*RESEARCH.claims, person]}
    )
    brief = BRIEF.model_copy(update={"research": research})
    result, _ = write({**DRAFT, "recipient": recipient}, brief=brief)
    assert result.email.greeting.startswith(greeting)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))
    return private_dir()


def test_the_example_for_the_same_organisation_is_left_out(home):
    (home / "examples").mkdir()
    (home / "examples" / "northwind-turbines.txt").write_text("to Northwind")
    (home / "examples" / "other.txt").write_text("to someone else")
    assert load_examples("Northwind Turbines") == ["to someone else"]


def test_profile_and_match_are_saved(home):
    profile = demo.PROFILE_DATA
    assert cli.main(["profile", "--name", profile.name, "--about", profile.about]) == 0
    assert load_profile() == profile
    save_match("Northwind Turbines", MATCH)
    assert load_match("northwind turbines") == MATCH


def test_a_profile_from_an_older_version_has_to_be_saved_again(home):
    (home / "profile.json").write_text('{"name": "Alex Doe", "intro": "Hi", "subject": "Hi"}')
    assert load_profile() is None
