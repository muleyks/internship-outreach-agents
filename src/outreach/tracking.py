"""What was approved, sent and answered, in one SQLite file in the private folder.

An organisation has at most one row, and its status only moves forward:
approved -> sending -> sent. That is what stops a second email to the same organisation.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta

from outreach.models import Mail
from outreach.paths import private_dir

REMIND_AFTER_DAYS = 10

TABLE = """
CREATE TABLE IF NOT EXISTS mails (
    organisation TEXT PRIMARY KEY COLLATE NOCASE,
    mail TEXT NOT NULL,
    seal TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('approved', 'sending', 'sent')),
    sent_on TEXT,
    remind_on TEXT,
    reply TEXT,
    replied_on TEXT
)"""


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(private_dir() / "tracking.sqlite")
    connection.row_factory = sqlite3.Row
    try:
        with connection:  # commits, or rolls back after an error
            connection.execute(TABLE)
            yield connection
    finally:
        connection.close()


def find(organisation: str) -> sqlite3.Row | None:
    with _database() as db:
        query = "SELECT * FROM mails WHERE organisation = ?"
        return db.execute(query, (organisation,)).fetchone()


def everything() -> list[sqlite3.Row]:
    with _database() as db:
        return db.execute("SELECT * FROM mails ORDER BY remind_on IS NULL, remind_on").fetchall()


def approve(organisation: str, mail: Mail, seal: str) -> bool:
    """Save an approval. It replaces an older one, but never an email that went out."""
    with _database() as db:
        done = db.execute(
            "INSERT INTO mails (organisation, mail, seal, status) VALUES (?, ?, ?, 'approved') "
            "ON CONFLICT (organisation) DO UPDATE SET mail = excluded.mail, seal = excluded.seal "
            "WHERE status = 'approved'",
            (organisation, mail.model_dump_json(), seal),
        )
        return done.rowcount == 1


def start_sending(organisation: str, seal: str) -> bool:
    """Use up the approval. One statement, so two terminals cannot both succeed."""
    with _database() as db:
        done = db.execute(
            "UPDATE mails SET status = 'sending' "
            "WHERE organisation = ? AND seal = ? AND status = 'approved'",
            (organisation, seal),
        )
        return done.rowcount == 1


def finish_sending(organisation: str, sent: bool) -> bool:
    today = date.today()
    with _database() as db:
        done = db.execute(
            "UPDATE mails SET status = ?, sent_on = ?, remind_on = ? "
            "WHERE organisation = ? AND status = 'sending'",
            (
                "sent" if sent else "approved",
                today.isoformat() if sent else None,
                (today + timedelta(days=REMIND_AFTER_DAYS)).isoformat() if sent else None,
                organisation,
            ),
        )
        return done.rowcount == 1


def save_reply(organisation: str, text: str) -> bool:
    """An answer also ends the reminder."""
    with _database() as db:
        done = db.execute(
            "UPDATE mails SET reply = ?, replied_on = ?, remind_on = NULL "
            "WHERE organisation = ? AND status = 'sent'",
            (text, date.today().isoformat(), organisation),
        )
        return done.rowcount == 1


def set_reminder(organisation: str, day: date) -> bool:
    with _database() as db:
        done = db.execute(
            "UPDATE mails SET remind_on = ? WHERE organisation = ? AND status = 'sent'",
            (day.isoformat(), organisation),
        )
        return done.rowcount == 1
