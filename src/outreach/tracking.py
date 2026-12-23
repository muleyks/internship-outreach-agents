"""Who the user wrote to, when, and what came back. One SQLite file in the private folder.

The tool cannot send anything. The user sends the email and records it here.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta

from outreach.paths import private_dir

REMIND_AFTER_DAYS = 10

TABLE = """
CREATE TABLE IF NOT EXISTS contacts (
    organisation TEXT PRIMARY KEY COLLATE NOCASE,
    recipient TEXT NOT NULL,
    sent_on TEXT NOT NULL,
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
        query = "SELECT * FROM contacts WHERE organisation = ?"
        return db.execute(query, (organisation,)).fetchone()


def everything() -> list[sqlite3.Row]:
    """The next reminder first, and those without one last."""
    with _database() as db:
        query = "SELECT * FROM contacts ORDER BY remind_on IS NULL, remind_on, sent_on"
        return db.execute(query).fetchall()


def record_sent(organisation: str, recipient: str, day: date) -> bool:
    """False if this organisation is already there, so an earlier record is never lost."""
    remind_on = day + timedelta(days=REMIND_AFTER_DAYS)
    with _database() as db:
        done = db.execute(
            "INSERT OR IGNORE INTO contacts (organisation, recipient, sent_on, remind_on) "
            "VALUES (?, ?, ?, ?)",
            (organisation, recipient, day.isoformat(), remind_on.isoformat()),
        )
        return done.rowcount == 1


def save_reply(organisation: str, text: str) -> bool:
    """An answer also ends the reminder."""
    with _database() as db:
        done = db.execute(
            "UPDATE contacts SET reply = ?, replied_on = ?, remind_on = NULL "
            "WHERE organisation = ?",
            (text, date.today().isoformat(), organisation),
        )
        return done.rowcount == 1


def set_reminder(organisation: str, day: date) -> bool:
    with _database() as db:
        done = db.execute(
            "UPDATE contacts SET remind_on = ? WHERE organisation = ?",
            (day.isoformat(), organisation),
        )
        return done.rowcount == 1
