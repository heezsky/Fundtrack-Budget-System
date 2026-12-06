"""Email-and-code password reset (server-side logic, no UI).

Supabase Auth is not used by this project (accounts live in the ``users``
table with scrypt hashes), so this is the OTP bridge: a one-time code is mailed
to the account's address, verified here, and only then may the password change.

Security rules implemented:

* codes come from ``secrets`` (cryptographically secure), 6 digits, valid for
  10 minutes, and are stored only as a salted scrypt hash;
* at most 5 wrong guesses per code, then the code is locked;
* a 60 second resend cooldown and at most 5 requests per hour per address,
  enforced in the database so closing the window does not reset them;
* a new code supersedes older ones; a used, superseded or locked code is dead;
* a correct code yields a separate one-time reset token (stored hashed, valid
  10 minutes); the password change requires that token again;
* unknown addresses go through the same steps and timings, so nothing reveals
  whether an email is registered;
* codes, tokens, passwords and SMTP settings are never printed or logged.

Every operation uses its own database connection, so these functions are safe
to run on a worker thread while the UI keeps using the shared connection.
"""

import hashlib
import hmac
import re
import secrets
import sys
import threading

from core import mailer
from core.security import (
    hash_password,
    is_valid_email_format,
    password_problem,
    verify_password,
)
from database.connection import connect_db

CODE_LENGTH = 6
CODE_TTL_MINUTES = 10
TOKEN_TTL_MINUTES = 10
MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60
MAX_REQUESTS_PER_HOUR = 5

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email):
    return (email or "").strip().lower()


def is_valid_email(email):
    return is_valid_email_format(email)


def _token_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _deliver(email, code):
    """Send the code. Failures are logged without any secret or content."""
    body = (
        "Hello,\n\n"
        f"Your FundTrack password reset code is: {code}\n\n"
        f"It expires in {CODE_TTL_MINUTES} minutes and can be used once. "
        "If you did not ask to reset your password, you can ignore this email; "
        "your password has not been changed.\n\n"
        "FundTrack Budget Monitoring System"
    )
    try:
        mailer.send_email(email, "Your FundTrack password reset code", body)
    except mailer.MailError as error:
        print(
            f"[FundTrack] password reset email was not delivered ({error.reason}).",
            file=sys.stderr,
        )


def request_code(email):
    """Issue and email a code. Returns ``(status, seconds)``.

    status is one of ``sent`` (shown for registered and unknown addresses
    alike), ``invalid_email``, ``unconfigured``, ``cooldown`` or ``limit``.
    """
    email = normalize_email(email)
    if not is_valid_email(email):
        return "invalid_email", 0
    if not mailer.is_configured():
        return "unconfigured", 0

    code = f"{secrets.randbelow(10 ** CODE_LENGTH):0{CODE_LENGTH}d}"
    code_hash = hash_password(code)  # always computed, so timing is the same

    db = connect_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (email,))
        cur.execute(
            "DELETE FROM password_reset_codes WHERE created_at < now() - interval '1 day'"
        )

        cur.execute(
            "SELECT extract(epoch FROM (now() - created_at)) FROM password_reset_codes "
            "WHERE email=%s ORDER BY created_at DESC LIMIT 1",
            (email,),
        )
        latest = cur.fetchone()
        if latest and float(latest[0]) < RESEND_COOLDOWN_SECONDS:
            db.rollback()
            return "cooldown", int(RESEND_COOLDOWN_SECONDS - float(latest[0])) + 1

        cur.execute(
            "SELECT count(*) FROM password_reset_codes "
            "WHERE email=%s AND created_at > now() - interval '1 hour'",
            (email,),
        )
        if cur.fetchone()[0] >= MAX_REQUESTS_PER_HOUR:
            db.rollback()
            return "limit", 0

        cur.execute(
            "SELECT user_id FROM users WHERE lower(email)=%s AND is_active "
            "ORDER BY user_id LIMIT 1",
            (email,),
        )
        row = cur.fetchone()
        user_id = row[0] if row else None

        # Only the newest code works.
        cur.execute(
            "UPDATE password_reset_codes SET used_at=now() "
            "WHERE email=%s AND used_at IS NULL",
            (email,),
        )
        cur.execute(
            "INSERT INTO password_reset_codes (email, user_id, code_hash, expires_at) "
            "VALUES (%s, %s, %s, now() + %s * interval '1 minute')",
            (email, user_id, code_hash, CODE_TTL_MINUTES),
        )
        db.commit()
    finally:
        db.close()

    if user_id is not None:
        # Sent in the background so a registered and an unknown address take
        # the same time to answer.
        threading.Thread(target=_deliver, args=(email, code), daemon=True).start()
    return "sent", 0


def verify_code(email, code):
    """Check a code. Returns ``(status, value)``.

    ``ok`` carries the one-time reset token; ``invalid`` carries the attempts
    left; ``expired`` and ``locked`` carry ``None``.
    """
    email = normalize_email(email)
    code = (code or "").strip()
    if not is_valid_email(email) or not re.fullmatch(rf"\d{{{CODE_LENGTH}}}", code):
        return "invalid", None

    db = connect_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (email,))
        cur.execute(
            "SELECT reset_id, user_id, code_hash, attempts, expires_at <= now() "
            "FROM password_reset_codes "
            "WHERE email=%s AND used_at IS NULL AND verified_at IS NULL "
            "ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
            (email,),
        )
        row = cur.fetchone()
        if not row:
            db.rollback()
            return "invalid", None
        reset_id, user_id, code_hash, attempts, expired = row

        if expired:
            cur.execute(
                "UPDATE password_reset_codes SET used_at=now() WHERE reset_id=%s",
                (reset_id,),
            )
            db.commit()
            return "expired", None
        if attempts >= MAX_ATTEMPTS:
            db.rollback()
            return "locked", None

        matches = verify_password(code_hash, code)  # always run: same timing
        if user_id is not None and matches:
            token = secrets.token_urlsafe(32)
            cur.execute(
                "UPDATE password_reset_codes SET verified_at=now(), token_hash=%s, "
                "token_expires_at=now() + %s * interval '1 minute' WHERE reset_id=%s",
                (_token_digest(token), TOKEN_TTL_MINUTES, reset_id),
            )
            db.commit()
            return "ok", token

        attempts += 1
        if attempts >= MAX_ATTEMPTS:
            cur.execute(
                "UPDATE password_reset_codes SET attempts=%s, used_at=now() WHERE reset_id=%s",
                (attempts, reset_id),
            )
            db.commit()
            return "locked", None
        cur.execute(
            "UPDATE password_reset_codes SET attempts=%s WHERE reset_id=%s",
            (attempts, reset_id),
        )
        db.commit()
        return "invalid", MAX_ATTEMPTS - attempts
    finally:
        db.close()


def complete_reset(email, token, new_password):
    """Set the new password. Returns ``(status, info)``.

    ``ok`` carries ``(user_id, username, role)`` for the audit trail; ``weak``
    carries the reason; ``expired`` means the verification can no longer be used.
    """
    email = normalize_email(email)
    if not is_valid_email(email) or not token:
        return "expired", None

    problem = password_problem(new_password, email)
    if problem:
        return "weak", problem

    new_hash = hash_password(new_password)

    db = connect_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (email,))
        cur.execute(
            "SELECT reset_id, user_id, token_hash FROM password_reset_codes "
            "WHERE email=%s AND used_at IS NULL AND verified_at IS NOT NULL "
            "AND token_expires_at > now() ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
            (email,),
        )
        row = cur.fetchone()
        if not row or row[1] is None or not hmac.compare_digest(
            row[2] or "", _token_digest(token)
        ):
            db.rollback()
            return "expired", None
        reset_id, user_id, _digest = row

        cur.execute(
            "UPDATE users SET password=%s WHERE user_id=%s AND is_active "
            "RETURNING username, role",
            (new_hash, user_id),
        )
        user = cur.fetchone()
        if not user:
            db.rollback()
            return "expired", None

        # The code and token are single use; every other open code dies too.
        cur.execute(
            "UPDATE password_reset_codes SET used_at=now() "
            "WHERE email=%s AND used_at IS NULL",
            (email,),
        )
        db.commit()
        return "ok", (user_id, user[0], user[1])
    finally:
        db.close()
