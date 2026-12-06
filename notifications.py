"""Email notifications for important FundTrack actions.

Everything here is failure-tolerant on purpose: notifications never raise into
the screen that triggered them, because the database action has already been
saved and must not look (or become) undone when mail delivery fails. Each
helper opens its own connection so it can run on a worker thread while the UI
keeps using the shared connection.

Recipients come from the real ``users`` records (active accounts with a usable
email address). Secrets, passwords, reset codes and tokens are never included.
"""

import sys
import threading

from core import mailer
from database.connection import connect_db

# Roles that can review budget requests and manage the system.
ADMIN_ROLES = ("Admin", "Restricted Admin")


def _is_email(value):
    value = str(value or "").strip()
    return "@" in value and "." in value.split("@")[-1] and " " not in value


def _mask(address):
    name, _, domain = str(address or "").partition("@")
    return f"{name[:1]}{'*' * max(2, len(name) - 1)}@{domain}"


def _rows(sql, values=()):
    db = connect_db()
    cur = db.cursor()
    try:
        cur.execute(sql, values)
        return cur.fetchall()
    finally:
        cur.close()
        db.close()


def _emails(sql, values=()):
    try:
        rows = _rows(sql, values)
    except Exception:
        return []
    return [str(row[0]).strip() for row in rows if _is_email(row[0])]


def admin_emails():
    """Active administrators (Full Admin and Restricted Admin)."""
    return _emails(
        "SELECT email FROM users "
        "WHERE role IN ('Admin', 'Restricted Admin') AND is_active "
        "AND COALESCE(email, '') <> ''"
    )


def staff_emails():
    """Everyone who works with the budget: administrators and Staff."""
    return _emails(
        "SELECT email FROM users "
        "WHERE role IN ('Admin', 'Restricted Admin', 'Staff') AND is_active "
        "AND COALESCE(email, '') <> ''"
    )


def _deliver(recipients, subject, body):
    if not mailer.is_configured():
        return
    for address in dict.fromkeys(recipients):
        try:
            mailer.send_email(address, subject, body)
        except mailer.MailError as error:
            print(
                f"[FundTrack] notification to {_mask(address)} was not sent "
                f"({error.reason}).",
                file=sys.stderr,
            )
        except Exception:
            print(
                f"[FundTrack] notification to {_mask(address)} failed.",
                file=sys.stderr,
            )


def _dispatch(recipients, subject, body):
    """Send in the background; a mail failure never reaches the caller."""
    recipients = [address for address in dict.fromkeys(recipients) if _is_email(address)]
    if not recipients:
        return
    try:
        threading.Thread(
            target=_deliver,
            args=(recipients, subject, body),
            daemon=True,
        ).start()
    except Exception:
        pass


def _request_rows(request_id):
    return _rows(
        """
        SELECT br.budget_request_id,
               COALESCE(e.event_name, br.category_name, 'Unassigned'),
               br.budget_year,
               br.amount,
               COALESCE(br.purpose, br.reason, ''),
               br.status,
               u.username,
               u.email
        FROM budget_requests br
        JOIN users u ON br.requested_by=u.user_id
        LEFT JOIN events e ON br.event_id=e.event_id
        WHERE br.budget_request_id=%s
        """,
        (request_id,),
    )


def _request_summary(row):
    request_id, event, year, amount, purpose, status, requester, _email = row
    lines = [
        f"Request #:  {request_id}",
        f"Requested by:  {requester}",
        f"Event / Organization:  {event}",
        f"Budget Year:  {year}",
        f"Amount:  PHP {float(amount):,.2f}",
        f"Status:  {status}",
    ]
    if purpose:
        lines.append(f"Purpose:  {purpose}")
    return "\n".join(lines)


def budget_request_submitted(request_id):
    """Tell the administrators that a new request is waiting for review."""
    try:
        rows = _request_rows(request_id)
        if not rows:
            return
        _dispatch(
            admin_emails(),
            f"FundTrack: new budget request #{request_id} needs review",
            "A new budget request was submitted and is waiting in the "
            "Approval Workflow.\n\n"
            + _request_summary(rows[0])
            + "\n\nSign in to FundTrack to review it.",
        )
    except Exception:
        pass


def budget_request_decided(request_id, status, remarks=""):
    """Tell the requester that their request was approved or rejected."""
    try:
        rows = _request_rows(request_id)
        if not rows:
            return
        row = rows[0]
        requester_email = row[7]
        note = f"\n\nRemarks:  {remarks}" if remarks else ""
        _dispatch(
            [requester_email],
            f"FundTrack: your budget request #{request_id} was {str(status).lower()}",
            "The status of your budget request changed.\n\n"
            + _request_summary(row)
            + note
            + "\n\nSign in to FundTrack to see the details.",
        )
    except Exception:
        pass


def calendar_changed(action, title, day, details="", actor=""):
    """Tell staff that a calendar event was added, changed or cancelled."""
    try:
        labels = {
            "created": "New calendar event",
            "updated": "Calendar event changed",
            "cancelled": "Calendar event cancelled",
        }
        subject = labels.get(action, "Calendar event update")
        lines = [
            subject,
            "",
            f"Event:  {title}",
            f"Date:  {day}",
        ]
        if details:
            lines.append(f"Details:  {details}")
        if actor:
            lines.append(f"Updated by:  {actor}")
        lines.append("")
        lines.append("Sign in to FundTrack to see the calendar.")
        _dispatch(staff_emails(), f"FundTrack: {subject} - {title}", "\n".join(lines))
    except Exception:
        pass


_REMINDED_EVENTS = set()


def calendar_reminders(days_ahead=1):

    """Email staff about events happening in the next day or so.

    There is no server-side scheduler in this desktop application, so the
    reminder is sent while the application is open (once per event per
    session). Call it from the signed-in screens; it is safe to call often.
    """

    try:
        rows = _rows(
            "SELECT event_id, title, event_date, details FROM calendar_events "
            "WHERE event_date = CURRENT_DATE + make_interval(days => %s) "
            "ORDER BY event_date, title",
            (int(days_ahead),),
        )
    except Exception:
        return

    recipients = staff_emails()

    for event_id, title, day, details in rows:

        if event_id in _REMINDED_EVENTS:
            continue

        _REMINDED_EVENTS.add(event_id)

        lines = [
            "Reminder: an upcoming FundTrack calendar event",
            "",
            f"Event:  {title}",
            f"Date:  {day}",
        ]

        if details:
            lines.append(f"Details:  {details}")

        _dispatch(
            recipients,
            f"FundTrack reminder: {title} on {day}",
            "\n".join(lines),
        )


def account_changed(email, subject, body):
    """Tell an account owner that something about their account changed."""
    try:
        _dispatch([email], f"FundTrack: {subject}", body)
    except Exception:
        pass
