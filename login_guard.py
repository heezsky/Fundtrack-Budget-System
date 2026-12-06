"""Repeated-failure protection for the login screen.

Attempts are stored in the ``login_attempts`` table rather than in memory, so
restarting the application does not clear a lockout. Five failures inside
fifteen minutes lock that username for fifteen minutes; a successful sign-in
clears the failures.

If the table is unreachable the check fails open: a database outage must not
look like a lockout, and the sign-in itself will fail with a connection message
anyway.
"""

from datetime import datetime, timedelta

from database.connection import Error, query

MAX_FAILURES = 5
WINDOW_MINUTES = 15
LOCK_MINUTES = 15


def _clean(username):
    return str(username or "").strip().lower()[:255]


def lock_remaining(username):
    """Minutes left on a lockout (0 when the username may sign in)."""

    name = _clean(username)

    if not name:
        return 0

    try:
        rows = query(
            """
            SELECT COUNT(*), MAX(attempted_at)
            FROM login_attempts
            WHERE lower(username)=%s AND succeeded=FALSE
              AND attempted_at > now() - make_interval(mins => %s)
            """,
            (name, WINDOW_MINUTES),
            True,
        )
    except Error:
        return 0

    if not rows or not rows[0][0]:
        return 0

    failures, last = int(rows[0][0]), rows[0][1]

    if failures < MAX_FAILURES or last is None:
        return 0

    ready_at = last + timedelta(minutes=LOCK_MINUTES)

    if ready_at <= datetime.now(last.tzinfo):
        return 0

    remaining = (ready_at - datetime.now(last.tzinfo)).total_seconds() / 60

    return max(1, int(remaining + 0.999))


def record_failure(username):
    """Store one failed attempt; returns minutes locked (0 when not locked)."""

    try:
        query(
            "INSERT INTO login_attempts (username, succeeded) VALUES (%s, FALSE)",
            (_clean(username),),
            commit=True,
        )
    except Error:
        return 0

    return lock_remaining(username)


def record_success(username):
    """Clear the failures for a username after a successful sign-in."""

    try:
        query(
            "DELETE FROM login_attempts WHERE lower(username)=%s AND succeeded=FALSE",
            (_clean(username),),
            commit=True,
        )
    except Error:
        pass


def message(minutes):
    """The text shown when a sign-in is refused because of a lockout."""

    return (
        f"Too many failed sign-in attempts. Try again in about {minutes} "
        f"minute{'s' if minutes != 1 else ''}."
    )
