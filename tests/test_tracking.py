"""Guardrail 6. Mistakes it prevents: an email that goes out without the user, and a second one to
the same organisation because the first was forgotten."""

import ast
from datetime import date, timedelta
from pathlib import Path

import pytest

import outreach
from outreach import cli, demo, tracking
from outreach.models import Brief, SavedDraft
from outreach.store import save_draft

NAME = "Northwind Turbines"
TO = "data@northwind-turbines.example"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))


def listed(capsys):
    capsys.readouterr()
    cli.main(["list"])
    return capsys.readouterr().out


def test_nothing_in_the_tool_can_send_email():
    for file in Path(outreach.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [node.module]
            assert "smtplib" not in names, file


def test_a_sent_email_gets_a_reminder():
    day = date(2027, 1, 5)
    assert cli.main(["sent", NAME, "--to", TO, "--on", day.isoformat()]) == 0
    row = tracking.find(NAME.lower())
    assert (row["recipient"], row["sent_on"]) == (TO, "2027-01-05")
    later = day + timedelta(days=tracking.REMIND_AFTER_DAYS)
    assert row["remind_on"] == later.isoformat()


@pytest.mark.parametrize(
    ("address", "expected"),
    [({"to": TO}, TO), ({"form": demo.URL}, demo.URL), ({}, "a form on their site")],
)
def test_the_recipient_comes_from_the_draft(address, expected):
    research = demo.DemoResearcher().research(demo.URL)
    match = demo.DemoMatcher().match(research, demo.CV)
    brief = Brief(research=research, match=match, profile=demo.PROFILE_DATA, found=demo.FOUND)
    email = demo.DemoWriter().write(brief, None).model_copy(update=address)
    save_draft(NAME, SavedDraft(email=email, passed=True, problems=[], warnings=[], evidence={}))
    assert cli.main(["sent", NAME]) == 0
    assert tracking.find(NAME)["recipient"] == expected


def test_without_a_recipient_it_asks_for_one(capsys):
    assert cli.main(["sent", NAME]) == 1
    assert "--to" in capsys.readouterr().err


def test_writing_to_the_same_organisation_again_is_noticed(capsys):
    cli.main(["sent", NAME, "--to", TO, "--on", "2027-01-05"])
    assert cli.main(["sent", NAME, "--to", TO]) == 1
    assert "2027-01-05" in capsys.readouterr().err
    assert tracking.find(NAME)["sent_on"] == "2027-01-05"
    # And before any money is spent on another email.
    assert cli.main(["write", NAME, "--found", demo.FOUND]) == 1
    assert "2027-01-05" in capsys.readouterr().err


def test_the_list_shows_what_is_due_until_there_is_a_reply(capsys):
    cli.main(["sent", NAME, "--to", TO])
    assert "DUE" not in listed(capsys)
    assert cli.main(["remind", NAME, date.today().isoformat()]) == 0
    assert "DUE" in listed(capsys)
    assert cli.main(["reply", NAME, "They want to talk."]) == 0
    shown = listed(capsys)
    assert "They want to talk." in shown
    assert "DUE" not in shown


def test_an_unknown_name_is_not_saved_silently():
    assert cli.main(["reply", "Someone else", "Hi"]) == 1
    assert cli.main(["remind", "Someone else", "2027-01-05"]) == 1
