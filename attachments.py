"""Supporting documents for budget plans, expenses and liquidations.

Files are stored in the ``attachments`` table as bytes. The desktop client
talks to Postgres directly, so Supabase Storage would need the service-role key
inside the application: exactly what must never be shipped to a client. The
table has Row Level Security enabled and no policy for the public API roles, so
only the application's own connection can read a receipt.

Every upload is validated twice: the extension decides the expected type, and
the first bytes must match that type, so renaming an executable to ``.pdf`` is
refused. Nothing here is ever read by the Transparency View.
"""

import os
import tempfile
import io
import zipfile
from PIL import Image
from datetime import datetime
from pathlib import Path

from database.connection import Error, query

#: Largest file a receipt may be (5 MB).
MAX_BYTES = 5 * 1024 * 1024

#: Extension -> stored MIME type.
ALLOWED_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

#: Human-readable list for forms and messages.
ALLOWED_LABEL = "PDF, JPG, JPEG, PNG, WEBP, DOC or DOCX"

_MAGIC = {
    "application/pdf": (b"%PDF",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
}


class AttachmentProblem(Exception):
    """A file cannot be attached; the message is safe to show to a user."""


def _extension(name):
    return Path(str(name or "")).suffix.lower().lstrip(".")


def _looks_like(content, mime):
    """True when the file's first bytes match the type its extension claims."""

    if mime.startswith("image/"):
        expected_format = {
            "image/jpeg": "JPEG",
            "image/png": "PNG",
            "image/webp": "WEBP",
        }.get(mime)
        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.format != expected_format:
                    return False
                image.verify()
            return True
        except Exception:
            return False
    if mime == "application/pdf":
        return content.startswith(b"%PDF-") and b"%%EOF" in content[-1024:]
    if mime == "application/msword":
        # Legacy .doc files use the OLE Compound File signature.
        return content.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
    if mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = set(archive.namelist())
                return "[Content_Types].xml" in names and "word/document.xml" in names
        except (zipfile.BadZipFile, OSError):
            return False
    return any(content.startswith(signature) for signature in _MAGIC.get(mime, ()))


def check_file(path):
    """Validate a file on disk. Returns ``(name, mime, content)``.

    Raises :class:`AttachmentProblem` with a user-friendly reason, which never
    contains the database credentials or a stack trace.
    """

    file_path = Path(str(path or ""))

    if not file_path.is_file():
        raise AttachmentProblem("That file could not be found.")

    name = file_path.name

    if len(name) > 255:
        raise AttachmentProblem("The file name must be 255 characters or fewer.")

    mime = ALLOWED_TYPES.get(_extension(name))

    if not mime:
        raise AttachmentProblem(f"Attach a {ALLOWED_LABEL} file.")

    size = file_path.stat().st_size

    if size <= 0:
        raise AttachmentProblem("That file is empty.")

    if size > MAX_BYTES:
        raise AttachmentProblem("Attach a file of 5 MB or less.")

    content = file_path.read_bytes()

    if not _looks_like(content, mime):
        raise AttachmentProblem(
            f"That file is not a valid {mime.split('/')[-1].upper()} file. "
            "Its contents do not match its extension."
        )

    return name, mime, content


def _parent(kind, record_id):
    if kind not in ("expense", "liquidation", "budget"):
        raise ValueError("kind must be 'expense', 'liquidation', or 'budget'")

    if not str(record_id).isdigit():
        raise ValueError("record_id must be a number")

    return int(record_id)


def store(kind, record_id, path, uploaded_by):
    """Validate and save a file against an expense, liquidation, or budget plan."""

    parent_id = _parent(kind, record_id)
    name, mime, content = check_file(path)

    columns = {
        "expense": "expense_id",
        "liquidation": "liquidation_id",
        "budget": "budget_id",
    }[kind]

    query(
        f"""
        INSERT INTO attachments
            ({columns}, file_name, mime_type, file_size, content, uploaded_by)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (parent_id, name, mime, len(content), content, uploaded_by),
        commit=True,
    )

    return name


def listing(kind, record_id):
    """Metadata (no bytes) for the attachments of one record, newest first.

    A database failure is raised, not turned into an empty list: the Documents
    window must say the lookup failed instead of claiming there are none.
    """

    parent_id = _parent(kind, record_id)
    columns = {
        "expense": "expense_id",
        "liquidation": "liquidation_id",
        "budget": "budget_id",
    }[kind]

    rows = query(
        f"""
        SELECT a.attachment_id, a.file_name, a.mime_type, a.file_size,
               a.uploaded_at, COALESCE(u.username, '—')
        FROM attachments a
        LEFT JOIN users u ON a.uploaded_by=u.user_id
        WHERE a.{columns}=%s
        ORDER BY a.uploaded_at DESC, a.attachment_id DESC
        """,
        (parent_id,),
        True,
    )

    return rows or []


def counts(kind, record_ids):
    """``{record_id: attachment_count}`` for many records in one query.

    A table asks once for the whole page instead of running a COUNT per row.
    Records with no attachments are simply absent from the result.
    """

    if kind not in ("expense", "liquidation", "budget"):
        raise ValueError("kind must be 'expense', 'liquidation', or 'budget'")

    ids = sorted({int(value) for value in record_ids if str(value).isdigit()})

    if not ids:
        return {}

    columns = {
        "expense": "expense_id",
        "liquidation": "liquidation_id",
        "budget": "budget_id",
    }[kind]

    try:
        rows = query(
            f"SELECT {columns}, COUNT(*) FROM attachments "
            f"WHERE {columns} = ANY(%s) GROUP BY {columns}",
            (ids,),
            True,
        )
    except Error:
        return {}

    return {int(row[0]): int(row[1]) for row in rows or []}


def count(kind, record_id):
    """How many attachments one record has, for a detail view."""

    parent_id = _parent(kind, record_id)

    return counts(kind, [parent_id]).get(parent_id, 0)


def read(attachment_id):
    """``(file_name, mime_type, content)`` for one attachment."""

    rows = query(
        "SELECT file_name, mime_type, content FROM attachments "
        "WHERE attachment_id=%s",
        (int(attachment_id),),
        True,
    )

    if not rows:
        raise AttachmentProblem("That attachment no longer exists.")

    return rows[0][0], rows[0][1], bytes(rows[0][2])


def remove(attachment_id):
    """Delete one attachment. The audit row is written by the caller."""

    query(
        "DELETE FROM attachments WHERE attachment_id=%s",
        (int(attachment_id),),
        commit=True,
    )


def save_copy(attachment_id, target_path=None):
    """Write the file to a temporary folder so the desktop can open it.

    Returns the path written. The caller opens it with the operating system's
    default application and the file is removed when the app closes.
    """

    name, _mime, content = read(attachment_id)

    if target_path is None:
        folder = Path(tempfile.gettempdir()) / "fundtrack_receipts"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        target_path = folder / f"{stamp}_{Path(name).name}"

    target = Path(target_path)
    target.write_bytes(content)

    return str(target)


def open_externally(path):
    """Open a saved copy with the operating system's default application."""

    try:
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        elif os.uname().sysname == "Darwin":
            os.system(f'open "{path}"')
        else:
            os.system(f'xdg-open "{path}" >/dev/null 2>&1 &')
    except Exception:  # noqa: BLE001 - the OS may have no handler registered
        raise AttachmentProblem(
            "The file was saved but no application is registered to open it."
        )
