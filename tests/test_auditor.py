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
from outreach.models import Brief, Sentence
from outreach.pipeline import write_email

RESEARCH = demo.DemoResearcher().research(demo.URL)
MATCH = demo.DemoMatcher().match(RESEARCH, demo.CV)
BRIEF = Brief(research=RESEARCH, match=MATCH, profile=demo.PROFILE_DATA)
GOOD = demo.DemoWriter().write(BRIEF, None)


def verdict(*problems, email_problems=()):
    checks = [
        {"number": number, "comparison": "Compared.", "problem": problem}
        for number, problem in enumerate(problems, 1)
    ]
    return reply({"sentences": checks, "email_problems": list(email_problems)})


CLEAN = verdict(None, None, None)


def test_a_clean_audit_passes():
    client = FakeClient([CLEAN])
    assert ClaudeAuditor(Llm(client, Budget())).audit(GOOD, BRIEF, demo.CV).passed


def test_problems_reach_the_writer_and_the_next_draft_is_audited_again():
    class SpyWriter(demo.DemoWriter):
        revisions = []

        def write(self, brief, revision):
            self.revisions.append(revision)
            return super().write(brief, revision)

    client = FakeClient([verdict(None, "Too strong.", None, email_problems=["Filler."]), CLEAN])
    writer = SpyWriter()
    result = write_email(BRIEF, demo.CV, writer, ClaudeAuditor(Llm(client, Budget())))
    assert result.email == GOOD
    assert writer.revisions[1].problems == [
        f'"{GOOD.sentences[1].text}": Too strong.',
        "Filler.",
    ]


def test_an_email_the_auditor_keeps_rejecting_is_not_returned():
    client = FakeClient([verdict("Untrue.", None, None)] * 3)
    auditor = ClaudeAuditor(Llm(client, Budget()))
    result = write_email(BRIEF, demo.CV, demo.DemoWriter(), auditor)
    assert result.email is None
    assert "Untrue." in result.problems[0]


def test_an_audit_that_skips_a_sentence_does_not_count():
    incomplete = verdict(None, None)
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
