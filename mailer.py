"""Outgoing email for FundTrack, built only on the standard library.

Uses ``smtplib`` and ``email.message.EmailMessage``. Every setting comes from
environment variables (see ``.env.example``); nothing is hard-coded. Errors are
reduced to a short, secret-free reason so callers can log or show them safely.
"""

import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

_TIMEOUT_SECONDS = 20


class MailError(Exception):
    """Delivery failed. ``reason`` is a short label with no secrets in it."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _settings():
    host = os.getenv("SMTP_HOST", "").strip()
    try:
        port = int(os.getenv("SMTP_PORT", "587").strip() or 587)
    except ValueError:
        port = 587
    username = os.getenv("SMTP_USERNAME", "").strip()
    # Provider app passwords are often shown in groups ("abcd efgh ..."); the
    # spaces are only for reading, so they are dropped.
    password = "".join(os.getenv("SMTP_PASSWORD", "").split())
    from_email = os.getenv("SMTP_FROM_EMAIL", "").strip() or username
    use_ssl = os.getenv("SMTP_USE_SSL", "false").strip().lower() in ("1", "true", "yes")
    return host, port, username, password, from_email, use_ssl


def is_configured():
    """True when the SMTP variables needed to send mail are present."""
    host, _port, username, password, from_email, _ssl = _settings()
    if any("example.com" in value.lower() for value in (username, from_email)):
        return False  # .env.example placeholder was never replaced
    return bool(host and username and password and from_email)


def send_email(to_address, subject, body):
    """Send one plain-text email. Raises :class:`MailError` on any failure."""
    host, port, username, password, from_email, use_ssl = _settings()
    if not is_configured():
        raise MailError("not_configured")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr(("FundTrack", from_email))
    message["To"] = to_address
    message.set_content(body)

    context = ssl.create_default_context()
    try:
        if use_ssl:
            server = smtplib.SMTP_SSL(host, port, timeout=_TIMEOUT_SECONDS, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=_TIMEOUT_SECONDS)
        with server:
            server.ehlo()
            if not use_ssl:
                server.starttls(context=context)
                server.ehlo()
            server.login(username, password)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise MailError("authentication") from None
    except smtplib.SMTPRecipientsRefused:
        raise MailError("recipient_refused") from None
    except (smtplib.SMTPException, OSError, ssl.SSLError):
        raise MailError("send_failed") from None
