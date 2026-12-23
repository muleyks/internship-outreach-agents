"""Mistake it prevents: a sentence whose words can be traced but whose meaning goes too far.

These tests check what the code does with the auditor's verdict. Whether the verdict is right can
only be seen with the real model, in the live test at the end.
"""

import json
import os

import pytest
from fakes import FakeClient, reply

from outreach import demo
from outreach.agents.auditor import ClaudeAuditor
from outreach.llm import Budget, Llm, NoAnswer
from outreach.models import Brief, CvFact, Sentence
from outreach.pipeline import write_email

RESEARCH = demo.DemoResearcher().research(demo.URL)
MATCH = demo.DemoMatcher().match(RESEARCH, demo.CV)
BRIEF = Brief(research=RESEARCH, match=MATCH, profile=demo.PROFILE_DATA, found=demo.FOUND)
GOOD = demo.DemoWriter().write(BRIEF, None)


def verdict(*sentence_problems, email_problems=()):
    """An audit. Each problem is (kind, text). Sentences that are not mentioned are fine."""
    checks = [
        {"number": number, "comparison": "Compared.", "problem": None}
        for number in range(1, len(GOOD.sentences) + 1)
    ]
    for check, (kind, text) in zip(checks, sentence_problems, strict=False):
        check["problem"] = {"kind": kind, "text": text}
    whole = [{"kind": kind, "text": text} for kind, text in email_problems]
    return reply({"sentences": checks, "email_problems": whole})


CLEAN = verdict()


def test_a_clean_audit_passes():
    client = FakeClient([CLEAN])
    assert ClaudeAuditor(Llm(client, Budget())).audit(GOOD, BRIEF, demo.CV).passed


def test_problems_reach_the_writer_and_the_next_draft_is_audited_again():
    class SpyWriter(demo.DemoWriter):
        revisions = []

        def write(self, brief, revision):
            self.revisions.append(revision)
            return super().write(brief, revision)

    client = FakeClient(
        [verdict(("untrue", "Too strong."), email_problems=[("rule", "No link.")]), CLEAN]
    )
    writer = SpyWriter()
    result = write_email(BRIEF, demo.CV, writer, ClaudeAuditor(Llm(client, Budget())))
    assert result.email == GOOD
    assert writer.revisions[1].problems == [
        f'"{GOOD.sentences[0].text}": Too strong.',
        "No link.",
    ]


def test_a_note_on_style_is_shown_but_does_not_stop_the_email():
    client = FakeClient([verdict(("style", "Repeats itself."))])
    auditor = ClaudeAuditor(Llm(client, Budget()))
    result = write_email(BRIEF, demo.CV, demo.DemoWriter(), auditor)
    assert result.email == GOOD
    assert "Repeats itself." in result.warnings[0]


def test_an_email_the_auditor_keeps_rejecting_is_kept_apart_from_a_passed_one():
    client = FakeClient([verdict(("untrue", "Untrue."))] * 3)
    auditor = ClaudeAuditor(Llm(client, Budget()))
    result = write_email(BRIEF, demo.CV, demo.DemoWriter(), auditor)
    assert result.email is None
    assert result.rejected.email == GOOD
    assert "Untrue." in result.rejected.problems[0]


def test_an_audit_that_skips_a_sentence_does_not_count():
    incomplete = reply(
        {
            "sentences": [{"number": 1, "comparison": "Compared.", "problem": None}],
            "email_problems": [],
        }
    )
    auditor = ClaudeAuditor(Llm(FakeClient([incomplete, CLEAN]), Budget()))
    assert auditor.audit(GOOD, BRIEF, demo.CV).passed
    auditor = ClaudeAuditor(Llm(FakeClient([incomplete, incomplete]), Budget()))
    with pytest.raises(NoAnswer, match="every sentence"):
        auditor.audit(GOOD, BRIEF, demo.CV)


def test_the_auditor_does_not_see_the_reasons_of_the_other_agents():
    client = FakeClient([CLEAN])
    ClaudeAuditor(Llm(client, Budget())).audit(GOOD, BRIEF, demo.CV)
    request = json.dumps(client.requests[0]["messages"])
    assert demo.CV in request
    assert MATCH.reason not in request
    assert MATCH.to_learn not in request


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY")
def test_the_real_model_finds_an_exaggeration_that_code_cannot_see():
    import anthropic

    exaggerated = Sentence(
        text="I run the anomaly detection system that protects a pump manufacturer's factories.",
        evidence=["cv1", "profile"],
    )
    email = GOOD.model_copy(
        update={"paragraphs": [GOOD.paragraphs[0], [exaggerated], GOOD.paragraphs[2]]}
    )
    auditor = ClaudeAuditor(Llm(anthropic.Anthropic(), Budget(limit=0.50)))
    problems = auditor.audit(email, BRIEF, demo.CV).problems
    assert any(problem.startswith(f'"{exaggerated.text}"') for problem in problems)


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY")
def test_the_real_model_lets_a_fair_email_pass():
    import anthropic

    auditor = ClaudeAuditor(Llm(anthropic.Anthropic(), Budget(limit=0.50)))
    assert auditor.audit(GOOD, BRIEF, demo.CV).problems == []


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY")
def test_the_real_model_stops_a_result_whose_limit_is_only_in_the_cv():
    """From a real run: the auditor noticed the missing limit but called it a matter of style."""
    import anthropic

    result = "Built an anomaly detector for pump sensor data that found 90% of the faults."
    limit = "Most of that score came from duplicate rows shared by the training and test data."
    match = MATCH.model_copy(
        update={"cv_facts": [CvFact(id="cv1", text="Found 90% of the faults.", quote=result)]}
    )
    sentence = Sentence(
        text="I built an anomaly detector for pump sensor data that found 90% of the faults.",
        evidence=["cv1"],
    )
    opening, student, request = GOOD.paragraphs
    email = GOOD.model_copy(
        update={"paragraphs": [opening, [student[0], sentence, student[2]], request]}
    )
    auditor = ClaudeAuditor(Llm(anthropic.Anthropic(), Budget(limit=0.50)))
    brief = BRIEF.model_copy(update={"match": match})
    problems = auditor.audit(email, brief, f"Alex Doe. {result} {limit}").problems
    assert any(problem.startswith(f'"{sentence.text}"') for problem in problems)


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY")
def test_the_real_model_stops_a_forced_link():
    """From real runs: the user could not follow sentences like this one in their own emails."""
    import anthropic

    forced = Sentence(
        text="Sorting pump readings also means knowing which signals separate one class from "
        "another, like the gains on your gearbox.",
        evidence=["cv1", "c1"],
    )
    opening, student, request = GOOD.paragraphs
    email = GOOD.model_copy(update={"paragraphs": [opening, [*student, forced], request]})
    auditor = ClaudeAuditor(Llm(anthropic.Anthropic(), Budget(limit=0.50)))
    assert auditor.audit(email, BRIEF, demo.CV).problems != []
