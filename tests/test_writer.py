import json

import pytest
from fakes import FakeClient, reply

from outreach import cli, demo
from outreach.agents.writer import ClaudeWriter
from outreach.llm import Budget, Llm
from outreach.models import Claim
from outreach.paths import private_dir
from outreach.pipeline import write_email
from outreach.store import load_examples, load_match, load_profile, save_match

RESEARCH = demo.DemoResearcher().research(demo.URL)
MATCH = demo.DemoMatcher().match(RESEARCH, demo.CV)
DRAFT = {
    "topic": "gearbox temperature alarms",
    "recipient": None,
    "their_work": [
        {
            "text": "You flag unusual gearbox temperatures before a turbine fails.",
            "evidence": ["c1"],
        }
    ],
    "proof": [{"text": "I built an anomaly detector for pump sensor data.", "evidence": ["cv1"]}],
}
BAD = {**DRAFT, "topic": "innovative alarms"}


def write(*drafts, research=RESEARCH, examples=()):
    client = FakeClient([reply(draft) for draft in drafts])
    writer = ClaudeWriter(Llm(client, Budget()), demo.PROFILE_DATA, list(examples))
    result = write_email(research, MATCH, demo.CV, demo.PROFILE_DATA, writer, demo.DemoAuditor())
    return result, client


def sent(client, number):
    return json.loads(client.requests[number]["messages"][0]["content"])


def test_the_model_writes_the_middle_and_the_profile_the_rest():
    email = write(DRAFT)[0].email.render()
    assert email.startswith("Subject: Erasmus+ internship, July 2027: gearbox temperature alarms")
    assert demo.PROFILE_DATA.intro in email
    assert email.endswith("My CV is attached.\n\nBest regards,\nAlex Doe")


def test_a_rejected_draft_comes_back_with_its_problems():
    result, client = write(BAD, DRAFT)
    assert result.email is not None
    assert "innovative" in sent(client, 1)["problems"][0]
    assert "innovative alarms" in sent(client, 1)["rejected_draft"]


def test_the_writer_gets_the_chosen_facts_but_not_the_cv():
    _, client = write(DRAFT)
    assert sent(client, 0)["cv_facts"][0]["quote"] == MATCH.cv_facts[0].quote
    assert "Alex Doe" not in str(client.requests)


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
    result, _ = write({**DRAFT, "recipient": recipient}, research=research)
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
    arguments = ["--name", profile.name, "--subject", profile.subject, "--intro", profile.intro]
    assert cli.main(["profile", *arguments]) == 0
    assert load_profile() == profile
    save_match("Northwind Turbines", MATCH)
    assert load_match("northwind turbines") == MATCH
