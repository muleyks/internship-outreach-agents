"""Fictional agents that run the pipeline without an API key. Real agents replace them later."""

from __future__ import annotations

from datetime import UTC, datetime

from outreach.models import (
    Brief,
    Claim,
    CvFact,
    Email,
    Match,
    Profile,
    Research,
    Review,
    Sentence,
    Source,
)
from outreach.pipeline import Agents, Revision

URL = "https://northwind-turbines.example"
PAGE = "Northwind Turbines flags unusual gearbox temperatures before a turbine fails."
CV = "Alex Doe. Built an anomaly detector for pump sensor data in Python."
FOUND = "I found Northwind Turbines while looking for companies that work on wind turbine faults."

PROFILE_DATA = Profile(
    name="Alex Doe",
    about="I'm a final-year Computer Engineering student looking for an Erasmus+ internship from "
    "July 2027.",
)


class DemoResearcher:
    def research(self, url: str) -> Research:
        source = Source(id="s1", url=url, fetched_at=datetime.now(UTC), text=PAGE)
        claim = Claim(
            id="c1",
            text="They detect gearbox faults early.",
            source_id="s1",
            quote="flags unusual gearbox temperatures",
        )
        return Research(organisation="Northwind Turbines", sources=[source], claims=[claim])


class DemoMatcher:
    def match(self, research: Research, cv: str) -> Match:
        fact = CvFact(
            id="cv1",
            text="Built an anomaly detector for sensor data.",
            quote="Built an anomaly detector for pump sensor data in Python.",
        )
        return Match(
            decision="write",
            reason="Both detect anomalies in machine sensor data.",
            claim_id="c1",
            cv_facts=[fact],
            to_learn="How gearbox alarms are tuned on real turbines.",
        )


class DemoWriter:
    def write(self, brief: Brief, revision: Revision | None) -> Email:
        def sentence(text: str, *evidence: str) -> Sentence:
            return Sentence(text=text, evidence=list(evidence))

        return Email(
            to=None,
            subject="Erasmus+ internship: gearbox temperature alarms",
            greeting="Dear Northwind Turbines team,",
            paragraphs=[
                [
                    sentence(
                        "I found Northwind Turbines while looking for companies that work on wind "
                        "turbine faults.",
                        "found",
                    ),
                    sentence("You flag unusual gearbox temperatures before a turbine fails.", "c1"),
                ],
                [
                    sentence(
                        "I'm a final-year Computer Engineering student, and I built an anomaly "
                        "detector for pump sensor data in Python.",
                        "profile",
                        "cv1",
                    ),
                    sentence(
                        "Both come down to finding readings that do not look normal, and I would "
                        "like to learn how such alarms are tuned on real machines.",
                        "c1",
                        "cv1",
                    ),
                ],
                [
                    sentence(
                        "Would you have 15 minutes for a call about gearbox alarms and an Erasmus+ "
                        "internship from July 2027?",
                        "ask",
                        "c1",
                        "profile",
                    )
                ],
            ],
            closing=f"Best regards,\n{brief.profile.name}",
        )


class DemoAuditor:
    def audit(self, email: Email, brief: Brief, cv: str) -> Review:
        return Review()


def demo_agents() -> Agents:
    return Agents(DemoResearcher(), DemoMatcher(), DemoWriter(), DemoAuditor())
