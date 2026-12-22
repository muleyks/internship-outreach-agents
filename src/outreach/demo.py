"""Fictional agents that run the pipeline without an API key. Real agents replace them later."""

from __future__ import annotations

from datetime import UTC, datetime

from outreach.models import Claim, CvFact, Email, Match, Research, Review, Sentence, Source
from outreach.pipeline import Agents

URL = "https://northwind-turbines.example"
PAGE = "Northwind Turbines flags unusual gearbox temperatures before a turbine fails."
CV = "Alex Doe. Built an anomaly detector for pump sensor data in Python."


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
            quote="Built an anomaly detector for pump sensor data",
        )
        return Match(
            decision="write",
            reason="Both detect anomalies in machine sensor data.",
            claim_id="c1",
            cv_fact=fact,
        )


class DemoWriter:
    def write(self, research: Research, match: Match, feedback: list[str]) -> Email:
        return Email(
            subject="Internship: anomaly detection for gearboxes",
            greeting="Dear Northwind team,",
            sentences=[
                Sentence(
                    text="You flag unusual gearbox temperatures before a turbine fails.",
                    evidence=["c1"],
                ),
                Sentence(
                    text="I built an anomaly detector for pump sensor data in Python.",
                    evidence=["cv1"],
                ),
                Sentence(text="Would you be open to an intern next summer?"),
            ],
            closing="Best regards,\nAlex Doe",
        )


class DemoAuditor:
    def audit(self, email: Email, research: Research, match: Match, cv: str) -> Review:
        return Review()


def demo_agents() -> Agents:
    return Agents(DemoResearcher(), DemoMatcher(), DemoWriter(), DemoAuditor())
