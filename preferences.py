"""Saved login identifiers that survive a restart, and never hold secrets.

Only the email or username typed on the login screen is stored, and only after
a successful sign-in with "Remember me" ticked. Signing in checks the password
directly against the ``users`` table and issues no session token, so there is
nothing safe to keep that would sign the user back in. This file must never
contain a password, a password hash, a hint, or an authentication token.

The list lives in the current operating-system user's own application-data
folder (``%LOCALAPPDATA%\\FundTrack`` on Windows, ``~/.config/fundtrack``
elsewhere), never in the shared project folder, so it is not committed to
source control and is not shown to another Windows user.
"""

import json
import os
import sys
from pathlib import Path

MAX_SAVED = 8
_FILE_NAME = "saved_logins.json"

# Older versions kept one identifier beside the code; it is migrated once.
_LEGACY_STORE = Path(__file__).resolve().parent.parent / ".fundtrack_prefs.json"


def _folder():
    """The per-user folder for FundTrack's local settings."""

    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "FundTrack"
        return Path.home() / "AppData" / "Local" / "FundTrack"

    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "fundtrack"


def _store():
    return _folder() / _FILE_NAME


def _clean(identifier):
    return str(identifier or "").strip()[:255]


def _read():
    try:
        with _store().open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = None

    if isinstance(data, dict) and isinstance(data.get("identifiers"), list):
        items = []
        for value in data["identifiers"]:
            value = _clean(value)
            if value and value.lower() not in [i.lower() for i in items]:
                items.append(value)
        return items[:MAX_SAVED]

    return _migrate_legacy()


def _migrate_legacy():
    """Carry the single identifier of an older install into the new list."""

    try:
        with _LEGACY_STORE.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []

    items = []
    if isinstance(data, dict) and data.get("remember_me"):
        value = _clean(data.get("identifier"))
        if value:
            items.append(value)

    if _write(items):
        try:
            _LEGACY_STORE.unlink()
        except OSError:
            pass

    return items


def _write(items):
    folder = _folder()
    target = _store()
    temp = target.with_name(target.name + ".tmp")

    try:
        folder.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(folder, 0o700)
        except OSError:
            pass

        with temp.open("w", encoding="utf-8") as handle:
            json.dump({"identifiers": list(items)}, handle)
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, target)
    except OSError:
        # A read-only profile only costs the convenience, never the sign-in.
        try:
            temp.unlink()
        except OSError:
            pass
        return False

    return True


def saved_identifiers():
    """Saved identifiers, most recently used first."""

    return _read()


def remembered_identifier():
    """The most recently used identifier to prefill, or an empty string."""

    items = _read()
    return items[0] if items else ""


def suggestions(typed=""):
    """Saved identifiers that match ``typed`` (all of them when it is empty
    or already exactly one of them), most recent first."""

    items = _read()
    needle = _clean(typed).lower()

    if not needle or needle in [item.lower() for item in items]:
        return items

    starts = [i for i in items if i.lower().startswith(needle)]
    inside = [i for i in items if needle in i.lower() and i not in starts]
    return starts + inside


def remember(identifier):
    """Save ``identifier`` (moving it to the top); an empty value does nothing."""

    value = _clean(identifier)

    if not value:
        return

    items = [i for i in _read() if i.lower() != value.lower()]
    _write(([value] + items)[:MAX_SAVED])


def forget(identifier):
    """Remove one saved identifier so it is no longer suggested."""

    value = _clean(identifier).lower()
    _write([i for i in _read() if i.lower() != value])
