"""Send one approved email through the user's own Gmail account.

Only the command line uses this module. No agent can reach it.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import smtplib
from email.headerregistry import Address
from email.message import EmailMessage
from pathlib import Path

from outreach.models import Mail

HOST = "smtp.gmail.com"
PORT = 465
HEADERS = re.compile(r"To: *(?P<to>[^\n]*)\nSubject: *(?P<subject>[^\n]*)\n\s*\n(?P<body>.+)", re.S)


class NotSent(RuntimeError):
    """The email certainly did not go out."""


class MaybeSent(RuntimeError):
    """The connection broke while sending, so nobody here knows whether it went out."""


def parse_mail(text: str, sender: str, attachment: Path | None) -> Mail:
    """Read a text that starts with "To:" and "Subject:" lines, as `outreach show` prints it."""
    parts = HEADERS.fullmatch(text.replace("\r\n", "\n").strip())
    if not parts:
        raise ValueError("Start the file with a To: line, a Subject: line and an empty line.")
    return Mail(
        sender=sender,
        to=parts["to"].strip(),
        subject=parts["subject"].strip(),
        body=parts["body"].strip(),
        attachment=attachment,
    )


def seal(mail: Mail) -> str:
    """A fingerprint of everything the user approved. Any change gives a different one."""
    content = mail.model_dump(mode="json")
    if mail.attachment:
        content["attachment_sha256"] = hashlib.sha256(mail.attachment.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def send(mail: Mail, name: str, password: str) -> None:
    message = _message(mail, name)
    try:
        server = smtplib.SMTP_SSL(HOST, PORT, timeout=30)
    except (OSError, smtplib.SMTPException) as error:
        raise NotSent(f"Could not reach Gmail: {error}") from error
    try:
        try:
            server.login(mail.sender, password)
        except (OSError, smtplib.SMTPException) as error:
            raise NotSent("Gmail did not accept the address and app password.") from error
        try:
            server.send_message(message)
        except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused) as error:
            raise NotSent(f"Gmail refused the email: {error}") from error
        except (OSError, smtplib.SMTPException) as error:
            raise MaybeSent(str(error)) from error
        with contextlib.suppress(OSError, smtplib.SMTPException):
            server.quit()
    finally:
        server.close()


def _message(mail: Mail, name: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = Address(name, addr_spec=mail.sender)
    message["To"] = mail.to
    message["Subject"] = mail.subject
    message.set_content(mail.body)
    if mail.attachment:
        message.add_attachment(
            mail.attachment.read_bytes(),
            maintype="application",
            subtype="pdf",
            filename=mail.attachment.name,
        )
    return message
