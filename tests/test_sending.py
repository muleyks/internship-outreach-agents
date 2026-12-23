"""Guardrail 6. Mistakes it prevents: an email nobody approved, a text that changed after the
approval, and a second email to the same organisation."""

import ast
import smtplib
from datetime import date, timedelta
from pathlib import Path

import pytest

import outreach
from outreach import cli, demo, tracking
from outreach.models import Claim, SavedDraft
from outreach.paths import private_dir
from outreach.store import save_draft, save_profile, save_research

NAME = "Northwind Turbines"
TO = "data@northwind-turbines.example"
TEXT = f"""To: {TO}
Subject: Erasmus+ internship: gearbox alarms

Dear Ada,

I built an anomaly detector. Could we talk for 15 minutes? My CV is attached.

Best regards,
Alex Doe
"""


class Gmail:
    """Stands in for smtplib.SMTP_SSL and keeps what would have gone out."""

    def __init__(self):
        self.sent = []
        self.login_error = self.send_error = None

    def __call__(self, host, port, timeout):
        return self

    def login(self, address, password):
        if self.login_error:
            raise self.login_error

    def send_message(self, message):
        if self.send_error:
            raise self.send_error
        self.sent.append(message)

    def quit(self):
        pass

    def close(self):
        pass


@pytest.fixture
def gmail(monkeypatch):
    server = Gmail()
    monkeypatch.setattr(smtplib, "SMTP_SSL", server)
    return server


@pytest.fixture
def setup(tmp_path, monkeypatch, gmail):
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))
    monkeypatch.setenv("GMAIL_ADDRESS", "alex@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "made up")
    research = demo.DemoResearcher().research(demo.URL)
    source = research.sources[0].model_copy(update={"text": f"{demo.PAGE} Data team: {TO}"})
    contact = Claim(id="c2", text="An address.", source_id="s1", quote=f"Data team: {TO}")
    save_research(
        research.model_copy(update={"sources": [source], "claims": [*research.claims, contact]})
    )
    save_profile(demo.PROFILE_DATA)
    (tmp_path / "mail.txt").write_text(TEXT)
    (tmp_path / "cv.pdf").write_bytes(b"%PDF made up")
    return tmp_path


def approve(folder, monkeypatch, typed=TO, terminal=True, attach=True):
    monkeypatch.setattr("sys.stdin.isatty", lambda: terminal, raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt: typed)
    attachment = ["--attach", str(folder / "cv.pdf")] if attach else []
    return cli.main(["approve", NAME, "--file", str(folder / "mail.txt"), *attachment])


def send():
    return cli.main(["send", NAME])


def test_an_approved_email_goes_out_once(setup, monkeypatch, gmail):
    assert approve(setup, monkeypatch) == 0
    assert gmail.sent == []  # approving is not sending
    assert send() == 0
    [message] = gmail.sent
    assert (message["To"], message["From"]) == (TO, "Alex Doe <alex@example.com>")
    body = message.get_body().get_content()
    assert body.strip() == TEXT.split("\n\n", 1)[1].strip()
    assert [part.get_filename() for part in message.iter_attachments()] == ["cv.pdf"]
    # Neither sending again nor approving again leads to a second email.
    assert send() == 1
    assert approve(setup, monkeypatch) == 1
    assert send() == 1
    assert len(gmail.sent) == 1


@pytest.mark.parametrize("answer", [{"typed": ""}, {"typed": "yes"}, {"terminal": False}])
def test_without_approval_nothing_goes_out(setup, monkeypatch, gmail, answer):
    assert approve(setup, monkeypatch, **answer) == 1
    assert send() == 1
    assert gmail.sent == []


@pytest.mark.parametrize("part", ["Dear Ada", "gearbox alarms", TO])
def test_one_changed_letter_after_the_approval_stops_the_email(setup, monkeypatch, gmail, part):
    approve(setup, monkeypatch)
    with tracking._database() as db:
        db.execute("UPDATE mails SET mail = replace(mail, ?, ?)", (part, part[:-1] + "x"))
    assert cli.main(["send", NAME, "--to-me"]) == 1
    assert send() == 1
    assert gmail.sent == []


def test_a_changed_attachment_or_sender_stops_the_email(setup, monkeypatch, gmail):
    approve(setup, monkeypatch)
    monkeypatch.setenv("GMAIL_ADDRESS", "other@example.com")
    assert send() == 1
    monkeypatch.setenv("GMAIL_ADDRESS", "alex@example.com")
    (setup / "cv.pdf").write_bytes(b"%PDF another file")
    assert send() == 1
    assert gmail.sent == []


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (TO, "ada@northwind-turbines.example", "not in the saved research"),
        ("Dear Ada", "Dear [Name]", "placeholder"),
        ("Subject: Erasmus+", "Subject: one two three four Erasmus+ internship", "8 words"),
        ("To: ", "", "To: line"),
    ],
)
def test_a_text_edited_by_hand_is_checked_too(setup, monkeypatch, capsys, old, new, expected):
    (setup / "mail.txt").write_text(TEXT.replace(old, new))
    assert approve(setup, monkeypatch) == 1
    assert expected in capsys.readouterr().err


def test_a_forgotten_attachment_is_noticed(setup, monkeypatch, capsys):
    assert approve(setup, monkeypatch, attach=False) == 1
    assert "--attach" in capsys.readouterr().err


def test_a_draft_that_did_not_pass_cannot_be_approved(setup, capsys):
    email = demo.DemoWriter().write(
        outreach.models.Brief(
            research=demo.DemoResearcher().research(demo.URL),
            match=demo.DemoMatcher().match(None, demo.CV),
            profile=demo.PROFILE_DATA,
            found=demo.FOUND,
        ),
        None,
    )
    save_draft(
        NAME, SavedDraft(email=email, passed=False, problems=["Bad."], warnings=[], evidence={})
    )
    assert cli.main(["approve", NAME]) == 1
    assert "no draft that passed" in capsys.readouterr().err


def test_a_test_email_goes_only_to_the_user(setup, monkeypatch, gmail):
    assert cli.main(["send", NAME, "--to-me"]) == 1  # not even that without approval
    approve(setup, monkeypatch)
    assert cli.main(["send", NAME, "--to-me"]) == 0
    assert [message["To"] for message in gmail.sent] == ["alex@example.com"]
    assert send() == 0  # the approval is still there


def test_an_approval_is_used_up_only_once(setup, monkeypatch):
    approve(setup, monkeypatch)
    seal = tracking.find(NAME)["seal"]
    assert not tracking.start_sending(NAME, "another seal")
    assert tracking.start_sending(NAME, seal)
    assert not tracking.start_sending(NAME, seal)


def test_after_a_refusal_the_approval_can_be_used_again(setup, monkeypatch, gmail):
    approve(setup, monkeypatch)
    gmail.login_error = smtplib.SMTPAuthenticationError(535, b"no")
    assert send() == 1
    gmail.login_error = None
    assert send() == 0


def test_after_a_broken_connection_it_is_not_sent_twice(setup, monkeypatch, gmail, capsys):
    approve(setup, monkeypatch)
    gmail.send_error = smtplib.SMTPServerDisconnected("gone")
    assert send() == 1
    assert "Sent folder" in capsys.readouterr().err
    gmail.send_error = None
    assert send() == 1  # nobody knows yet whether it went out
    assert cli.main(["settle", NAME, "not-sent"]) == 0
    assert send() == 0


def test_the_list_shows_when_to_follow_up(setup, monkeypatch, capsys):
    approve(setup, monkeypatch)
    send()
    row = tracking.find(NAME.lower())
    later = date.today() + timedelta(days=tracking.REMIND_AFTER_DAYS)
    assert (row["sent_on"], row["remind_on"]) == (date.today().isoformat(), later.isoformat())
    cli.main(["remind", NAME, date.today().isoformat()])
    capsys.readouterr()
    cli.main(["list"])
    assert "DUE" in capsys.readouterr().out
    cli.main(["reply", NAME, "They want to talk."])
    capsys.readouterr()
    cli.main(["list"])
    shown = capsys.readouterr().out
    assert "They want to talk." in shown
    assert "DUE" not in shown


def test_only_the_command_line_can_send():
    root = Path(outreach.__file__).parent
    for file in root.rglob("*.py"):
        if file.name in ("cli.py", "sending.py"):
            continue
        for node in ast.walk(ast.parse(file.read_text())):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [node.module, *(alias.name for alias in node.names)]
            assert not {"smtplib", "outreach.sending", "sending"} & set(names), file


def test_the_tracking_file_is_in_the_private_folder(setup, monkeypatch):
    approve(setup, monkeypatch)
    assert (private_dir() / "tracking.sqlite").exists()
