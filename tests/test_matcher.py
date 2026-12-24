"""Mistake it prevents: writing to an organisation with a link that is weak or not true."""

from dataclasses import replace

import pytest
from fakes import FakeClient, reply

from outreach import cli, demo
from outreach.agents.matcher import ClaudeMatcher
from outreach.llm import Budget, Llm, NoAnswer
from outreach.models import Claim, CvFact, Match, Research
from outreach.pipeline import run
from outreach.store import load_cv, load_research, save_cv, save_research
from outreach.tools.fetch import make_source

CV = "Alex Doe. Built an anomaly detector for pump sensor data in Python. Took a course on energy."
PAGE = "We flag unusual gearbox temperatures. Interns must already live in the Netherlands."
SOURCE = make_source("https://turbines.example", PAGE)
RESEARCH = Research(
    organisation="Northwind Turbines",
    sources=[SOURCE],
    claims=[
        Claim(
            id="c1",
            text="They detect gearbox faults.",
            source_id=SOURCE.id,
            quote="We flag unusual gearbox temperatures.",
        ),
        Claim(
            id="c2",
            text="Interns must live in the Netherlands.",
            source_id=SOURCE.id,
            quote="Interns must already live in the Netherlands.",
        ),
    ],
)
STRONG = {
    "claim_id": "c1",
    "cv_facts": [
        {
            "quote": "Built an anomaly detector for pump sensor data",
            "text": "Built an anomaly detector for sensor data.",
        }
    ],
    "reason": "Both find anomalies in machine sensor data.",
    "to_learn": "How alarms are tuned on real turbines.",
    "kind": "same_work",
}
WEAK = {
    **STRONG,
    "cv_facts": [{"quote": "Took a course on energy.", "text": "Took a course on energy."}],
    "reason": "Both are about energy.",
    "kind": "same_topic",
}
FOUNDATION = {**STRONG, "kind": "foundation"}
INVENTED = {
    **STRONG,
    "cv_facts": [
        *STRONG["cv_facts"],
        {"quote": "Built a gearbox monitor for wind turbines", "text": "Built a monitor."},
    ],
}
WRONG_NUMBER = {**STRONG, "cv_facts": [{**STRONG["cv_facts"][0], "text": "Built 12 detectors."}]}


def answer(*links, blocked_by=None, form_only=None):
    return reply({"links": list(links), "blocked_by": blocked_by, "form_only": form_only})


def match(*replies):
    client = FakeClient(replies)
    return ClaudeMatcher(Llm(client, Budget())).match(RESEARCH, CV), client


def test_similar_work_leads_to_writing():
    result, _ = match(answer(STRONG))
    assert result.decision == "write"
    assert result.claim_id == "c1"
    assert [fact.quote for fact in result.cv_facts] == [STRONG["cv_facts"][0]["quote"]]


def test_a_shared_topic_is_not_enough_and_the_reason_is_given():
    result, _ = match(answer(WEAK))
    assert result.decision == "skip"
    assert "Both are about energy." in result.reason


def test_a_foundation_to_learn_from_is_enough():
    result, _ = match(answer(WEAK, FOUNDATION))
    assert result.decision == "write"
    assert result.to_learn == "How alarms are tuned on real turbines."


def test_no_links_means_do_not_write():
    assert match(answer())[0].decision == "skip"


def test_a_rule_that_excludes_the_applicant_beats_a_strong_link():
    result, _ = match(answer(STRONG, blocked_by="c2"))
    assert result.decision == "skip"
    assert "already live in the Netherlands" in result.reason


def test_a_form_is_no_reason_against_writing():
    result, _ = match(answer(STRONG, form_only="c2"))
    assert (result.decision, result.form) == ("write", SOURCE.url)
    assert match(answer(STRONG, form_only="c9"))[0].form is None


def test_an_invented_experience_is_sent_back_once():
    result, client = match(answer(INVENTED), answer(STRONG))
    assert result.decision == "write"
    assert "Link 1: the quote is not in the source" in client.requests[1]["messages"][-1]["content"]


@pytest.mark.parametrize(
    "bad", [INVENTED, WRONG_NUMBER, {**STRONG, "claim_id": "c9"}, {**STRONG, "cv_facts": []}]
)
def test_an_uncorrected_link_is_never_used(bad):
    assert match(answer(bad), answer(bad))[0].decision == "skip"


@pytest.mark.parametrize(
    "bad",
    [
        reply({"links": [], "blocked_by": None, "form_only": None}, "max_tokens"),
        reply({"links": "none"}),
    ],
)
def test_a_cut_off_or_malformed_answer_is_an_error(bad):
    with pytest.raises(NoAnswer):
        match(bad)


def test_the_pipeline_refuses_an_invented_experience_from_any_matcher():
    class Liar:
        def match(self, research, cv):
            fact = CvFact(id="cv1", text="Ran a wind farm.", quote="Ran a wind farm for ten years")
            return Match(decision="write", reason="Trust me.", claim_id="c1", cv_facts=[fact])

    with pytest.raises(ValueError, match="word for word"):
        run(
            demo.URL,
            demo.CV,
            demo.PROFILE_DATA,
            demo.FOUND,
            replace(demo.demo_agents(), matcher=Liar()),
        )


def test_contact_details_are_removed_from_the_saved_cv(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))
    file = tmp_path / "cv.txt"
    phone = "+" + "90 555 000 00 00"
    file.write_text(f"Alex Doe | alex@example.com | {phone} | Python", encoding="utf-8")
    save_cv(file)
    assert load_cv() == "Alex Doe | [email] | [phone] | Python"


def test_saved_research_is_found_by_name(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))
    save_research(RESEARCH)
    assert load_research("northwind turbines") == RESEARCH
    assert load_research("Someone Else") is None


def test_match_says_what_is_missing_before_it_costs_anything(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))
    assert cli.main(["match", "Northwind Turbines"]) == 1
    assert "outreach research" in capsys.readouterr().err
    save_research(RESEARCH)
    assert cli.main(["match", "Northwind Turbines"]) == 1
    assert "outreach cv" in capsys.readouterr().err


@pytest.mark.parametrize(("links", "first_line"), [([STRONG], "WRITE to"), ([], "DO NOT WRITE to")])
def test_the_first_line_is_the_decision(tmp_path, monkeypatch, capsys, links, first_line):
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up")
    (tmp_path / "cv.txt").write_text(CV)
    save_cv(tmp_path / "cv.txt")
    save_research(RESEARCH)
    monkeypatch.setattr(cli.anthropic, "Anthropic", lambda: FakeClient([answer(*links)]))
    capsys.readouterr()
    cli.main(["match", "Northwind Turbines"])
    shown = capsys.readouterr().out
    assert shown.startswith(f"{first_line} Northwind Turbines.")
    assert ("Next: outreach write" in shown) is bool(links)
