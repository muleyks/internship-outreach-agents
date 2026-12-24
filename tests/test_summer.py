"""The mandatory summer internship, with emails in Turkish.

Mistake it prevents: mixing up the two internships, and checks that only understand English.
"""

import json

import pytest
from fakes import FakeClient, reply

from outreach import cli, demo
from outreach.agents.auditor import ClaudeAuditor
from outreach.agents.writer import ClaudeWriter
from outreach.guards.draft import draft_problems
from outreach.llm import Budget, Llm
from outreach.models import Brief, Profile, Sentence
from outreach.paths import private_dir
from outreach.store import load_examples, load_profile

RESEARCH = demo.DemoResearcher().research(demo.URL)
PROFILE = Profile(
    kind="summer",
    language="tr",
    name="Alex Doe",
    about="Bilgisayar mühendisliği öğrencisiyim. Haziran 2027'de zorunlu yaz stajı arıyorum.",
)
BRIEF = Brief(
    research=RESEARCH,
    match=demo.DemoMatcher().match(RESEARCH, demo.CV),
    profile=PROFILE,
    found="Sizi rüzgar enerjisi şirketleri ararken buldum",
)
DRAFT = {
    "to": None,
    "recipient": None,
    "subject": "Zorunlu yaz stajı: dişli kutusu alarmları",
    "paragraphs": [
        {
            "sentences": [
                {"text": f"{BRIEF.found}.", "evidence": ["found"]},
                {
                    "text": "Dişli kutusundaki sıcaklık artışını önceden fark ediyorsunuz.",
                    "evidence": ["c1"],
                },
            ]
        },
        {
            "sentences": [
                {
                    "text": "Bilgisayar mühendisliği öğrencisiyim ve Haziran 2027'de zorunlu yaz "
                    "stajı arıyorum.",
                    "evidence": ["profile"],
                },
                {
                    "text": "Pompa verisindeki olağan dışı ölçümleri bulan bir program yazdım.",
                    "evidence": ["cv1"],
                },
            ]
        },
        {
            "sentences": [
                {
                    "text": "Zorunlu yaz stajı hakkında 15 dakikalık bir görüşme yapabilir miyiz?",
                    "evidence": ["ask"],
                }
            ]
        },
    ],
}


def written(draft=DRAFT, brief=BRIEF):
    client = FakeClient([reply(draft)])
    return ClaudeWriter(Llm(client, Budget()), []).write(brief, None), client


EMAIL, _ = written()


def test_a_good_turkish_email_passes():
    assert draft_problems(EMAIL, BRIEF) == []
    assert EMAIL.greeting == "Merhaba Northwind Turbines ekibi,"
    assert EMAIL.closing == "Saygılarımla,\nAlex Doe"


@pytest.mark.parametrize(
    ("text", "evidence", "expected"),
    [
        ("Erasmus stajı da olabilir.", ["profile"], "must not mention Erasmus"),
        ("Temmuz ayında başlayabilirim.", ["profile"], "does not contain Temmuz"),
        ("Stajım 20 iş günü.", ["profile"], "does not contain 20"),
        ("Yazınızı okudum.", ["c1"], "not confirmed"),
        ("Yenilikçi bir şirketsiniz.", ["c1"], "stock phrase"),
        ("İkisi de aynı soruya dayanıyor.", ["cv1"], "comparison"),
        ("çok " * 18 + "uzun.", ["cv1"], "18 is the limit"),
    ],
)
def test_the_checks_understand_turkish(text, evidence, expected):
    *start, request = EMAIL.paragraphs
    extra = [Sentence(text=text, evidence=evidence)]
    email = EMAIL.model_copy(update={"paragraphs": [*start, extra, request]})
    [problem] = draft_problems(email, BRIEF)
    assert expected in problem


def test_a_month_counts_in_either_language():
    english = PROFILE.model_copy(update={"about": "I am free in June 2027."})
    brief = BRIEF.model_copy(update={"profile": english})
    assert draft_problems(EMAIL, brief) == []


def test_the_prompts_name_the_right_internship():
    _, client = written()
    audit = {"sentences": [], "email_problems": []}
    checks = [
        {"number": number, "comparison": "Fine.", "problem": None}
        for number in range(1, len(EMAIL.sentences) + 1)
    ]
    auditor = FakeClient([reply({**audit, "sentences": checks})])
    ClaudeAuditor(Llm(auditor, Budget())).audit(EMAIL, BRIEF, demo.CV)
    for request in (client.requests[0], auditor.requests[0]):
        system = json.dumps(request["system"])
        assert "a mandatory summer internship" in system
        assert "Turkish" in system
        assert "Erasmus" not in system


def test_the_two_profiles_and_their_examples_are_kept_apart():
    assert cli.main(["profile", "--name", "Alex Doe", "--about", "Erasmus+ from July."]) == 0
    summer = ["profile", "--for", "summer", "--name", "Alex Doe", "--about"]
    assert cli.main([*summer, "Erasmus da olur."]) == 1
    assert load_profile("summer") is None
    assert cli.main([*summer, PROFILE.about]) == 0
    assert load_profile("summer") == PROFILE
    assert load_profile().language == "en"
    folder = private_dir() / "examples" / "summer"
    folder.mkdir(parents=True)
    (folder / "x.txt").write_text("Türkçe örnek")
    assert load_examples("Other", "summer") == ["Türkçe örnek"]
    assert load_examples("Other") == []
