import json

import pytest
from fakes import FakeClient, reply

from outreach import cli, demo
from outreach.agents.writer import ClaudeWriter
from outreach.llm import Budget, Llm
from outreach.models import Brief, Claim, SavedDraft
from outreach.paths import private_dir
from outreach.pipeline import write_email
from outreach.store import (
    load_examples,
    load_match,
    load_profile,
    save_cv,
    save_draft,
    save_match,
    save_profile,
    save_research,
)

RESEARCH = demo.DemoResearcher().research(demo.URL)
MATCH = demo.DemoMatcher().match(RESEARCH, demo.CV)
BRIEF = Brief(research=RESEARCH, match=MATCH, profile=demo.PROFILE_DATA, found=demo.FOUND)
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


def test_a_text_for_a_form_shows_the_page_instead_of_an_address():
    brief = BRIEF.model_copy(update={"match": MATCH.model_copy(update={"form": demo.URL})})
    result, _ = write({**DRAFT, "to": "someone@example.com"}, brief=brief)
    assert result.email.to is None
    assert result.email.render().startswith(f"For the form, see: {demo.URL}\n")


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


def test_a_rejected_draft_is_shown_with_a_clear_mark(home, capsys):
    draft = SavedDraft(
        email=GOOD,
        passed=False,
        problems=["Too strong."],
        warnings=["A bit long."],
        evidence=BRIEF.evidence,
    )
    save_draft("Northwind Turbines", draft)
    assert cli.main(["show", "northwind turbines"]) == 1
    shown = capsys.readouterr().out
    assert shown.startswith("DID NOT PASS THE CHECKS")
    for text in ("Too strong.", "A bit long.", GOOD.sentences[0].text):
        assert text in shown


def test_the_email_is_kept_as_a_file_and_edits_are_never_overwritten(home, tmp_path, capsys):
    def show(passed, problems):
        draft = SavedDraft(
            email=GOOD, passed=passed, problems=problems, warnings=[], evidence=BRIEF.evidence
        )
        save_draft("Northwind Turbines", draft)
        cli.main(["show", "Northwind Turbines"])
        return capsys.readouterr().out

    first, second = (tmp_path / "mails" / f"northwind-turbines{n}.txt" for n in ("", "-2"))
    assert str(first) in show(True, [])
    assert first.read_text().strip() == GOOD.render()
    show(True, [])
    assert not second.exists()  # the same email is not saved twice
    first.write_text("my own version")
    assert str(second) in show(False, ["Too strong."])
    assert first.read_text() == "my own version"
    assert second.read_text().startswith("DID NOT PASS THE CHECKS")


def test_the_plain_email_can_be_saved_and_edited(home, capsys):
    draft = SavedDraft(email=GOOD, passed=True, problems=[], warnings=[], evidence=BRIEF.evidence)
    save_draft("Northwind Turbines", draft)
    assert cli.main(["show", "Northwind Turbines", "--plain"]) == 0
    assert capsys.readouterr().out.strip() == GOOD.render()


def test_nothing_is_written_until_the_user_says_how_they_found_them(home, capsys):
    with pytest.raises(SystemExit):
        cli.main(["write", "Northwind Turbines"])
    assert "--found" in capsys.readouterr().err


def test_a_draft_that_was_paid_for_survives_a_later_failure(home, tmp_path, monkeypatch, capsys):
    cv = tmp_path / "cv.txt"
    cv.write_text(demo.CV)
    save_cv(cv)
    save_research(RESEARCH)
    save_match("Northwind Turbines", MATCH)
    save_profile(demo.PROFILE_DATA)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up")
    # The first draft is rejected by the checks in code, then the model stops early.
    client = FakeClient([reply(BAD), reply(DRAFT, stop_reason="max_tokens")])
    monkeypatch.setattr(cli.anthropic, "Anthropic", lambda: client)
    assert cli.main(["write", "Northwind Turbines", "--found", demo.FOUND]) == 1
    assert "stopped early" in capsys.readouterr().err
    cli.main(["show", "Northwind Turbines"])
    assert "Innovative internship" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("organisation", "url", "short"),
    [
        ("Example Energy-as-a-Service GmbH", "https://example.com/", "Example"),
        ("example.com", "https://www.example.com/", "Example"),
        ("Example Energy", "https://exampleenergy.com/en", "Example Energy"),
        ("Another Name", "https://example.com/", "Another Name"),
    ],
)
def test_the_greeting_uses_the_everyday_name(organisation, url, short):
    research = RESEARCH.model_copy(update={"organisation": organisation, "url": url})
    assert research.short_name == short
