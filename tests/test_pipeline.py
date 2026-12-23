from dataclasses import replace

import pytest
from pydantic import ValidationError

from outreach import demo
from outreach.models import Claim, Match, Research, Review
from outreach.pipeline import MAX_REVISIONS, run


class SpyWriter(demo.DemoWriter):
    def __init__(self):
        self.feedback = []

    def write(self, brief, revision):
        self.feedback.append(revision.problems if revision else None)
        return super().write(brief, revision)


class ScriptedAuditor:
    """Rejects the first `rejections` drafts."""

    def __init__(self, rejections):
        self.rejections = rejections

    def audit(self, email, brief, cv):
        self.rejections -= 1
        return Review(problems=["no source"] if self.rejections >= 0 else [])


def test_demo_runs_end_to_end():
    result = run(demo.URL, demo.CV, demo.PROFILE_DATA, demo.FOUND, demo.demo_agents())
    assert "gearbox" in result.email.render()


def test_rejected_draft_goes_back_to_the_writer_with_the_reason():
    writer = SpyWriter()
    agents = replace(demo.demo_agents(), writer=writer, auditor=ScriptedAuditor(rejections=1))
    assert run(demo.URL, demo.CV, demo.PROFILE_DATA, demo.FOUND, agents).email is not None
    assert writer.feedback == [None, ["no source"]]


def test_a_draft_that_never_passes_is_not_returned():
    writer = SpyWriter()
    agents = replace(demo.demo_agents(), writer=writer, auditor=ScriptedAuditor(rejections=99))
    result = run(demo.URL, demo.CV, demo.PROFILE_DATA, demo.FOUND, agents)
    assert result.email is None
    assert result.rejected.problems == ["no source"]
    assert len(writer.feedback) == 1 + MAX_REVISIONS


def test_a_draft_that_fails_the_code_checks_never_reaches_the_auditor():
    class Careless(SpyWriter):
        def write(self, brief, revision):
            email = super().write(brief, revision)
            return email if revision else email.model_copy(update={"greeting": "Dear [Name],"})

    class CountingAuditor(demo.DemoAuditor):
        calls = 0

        def audit(self, *args):
            self.calls += 1
            return super().audit(*args)

    writer, auditor = Careless(), CountingAuditor()
    agents = replace(demo.demo_agents(), writer=writer, auditor=auditor)
    result = run(demo.URL, demo.CV, demo.PROFILE_DATA, demo.FOUND, agents)
    assert "[" not in result.email.render()
    assert "placeholder" in writer.feedback[1][0]
    assert auditor.calls == 1


def test_no_strong_link_means_nothing_is_written():
    class Skip:
        def match(self, research, cv):
            return Match(decision="skip", reason="No real overlap.")

    writer = SpyWriter()
    result = run(
        demo.URL,
        demo.CV,
        demo.PROFILE_DATA,
        demo.FOUND,
        replace(demo.demo_agents(), matcher=Skip(), writer=writer),
    )
    assert result.email is None
    assert writer.feedback == []


def test_a_claim_without_a_known_source_is_invalid():
    claim = Claim(id="c1", text="They are great.", source_id="nowhere", quote="great")
    with pytest.raises(ValidationError, match="unknown source"):
        Research(organisation="X", sources=[], claims=[claim])


def test_deciding_to_write_needs_a_cv_fact():
    with pytest.raises(ValidationError, match="needs both"):
        Match(decision="write", reason="Feels right.", claim_id="c1")
