"""Fictional agents that run the pipeline without an API key. Real agents replace them later."""

from __future__ import annotations

from datetime import UTC, datetime

from outreach.models import (
    PROFILE,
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

PROFILE_DATA = Profile(
    name="Alex Doe",
    subject="Erasmus+ internship, July 2027",
    intro="I'm a final-year Computer Engineering student looking for an Erasmus+ internship from "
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
    def write(self, research: Research, match: Match, revision: Revision | None) -> Email:
        profile = PROFILE_DATA
        return Email(
            subject=f"{profile.subject}: gearbox temperature alarms",
            greeting="Dear Northwind Turbines team,",
            paragraphs=[
                [Sentence(text=profile.intro, evidence=[PROFILE])],
                [
                    Sentence(
                        text="You flag unusual gearbox temperatures before a turbine fails, and I "
                        "would like to learn how such alarms are tuned on real machines.",
                        evidence=["c1"],
                    )
                ],
                [
                    Sentence(
                        text="I built an anomaly detector for pump sensor data in Python, so I "
                        "have a base to start from.",
                        evidence=["cv1"],
                    )
                ],
                [
                    Sentence(text=profile.question, evidence=[PROFILE]),
                    Sentence(text=profile.attachment, evidence=[PROFILE]),
                ],
            ],
            closing=f"Best regards,\n{profile.name}",
        )


class DemoAuditor:
    def audit(self, email: Email, research: Research, match: Match, cv: str) -> Review:
        return Review()


def demo_agents() -> Agents:
    return Agents(DemoResearcher(), DemoMatcher(), DemoWriter(), DemoAuditor())
