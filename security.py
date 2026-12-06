"""Password hashing, password policy and shared input validation.

Uses scrypt from the standard library, so no extra dependency is required.
Stored values look like ``scrypt$16384$8$1$<salt hex>$<key hex>``.
"""

import hashlib
import hmac
import re
import secrets
import string

# scrypt parameters (stdlib only, no extra dependency). 2**14 keeps a login
# under ~100 ms while making offline cracking expensive.
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_LEN = 32
_PREFIX = "scrypt"


def hash_password(password):
    """Hash a password (or security answer) with a per-value random salt."""
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_LEN,
    )
    return f"{_PREFIX}${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${key.hex()}"


def password_needs_rehash(stored):
    """True for legacy values (unsalted SHA-256 or plain text)."""
    return not str(stored or "").startswith(f"{_PREFIX}$")


def verify_password(stored, given):
    """Check a password against a stored value, including legacy formats.

    Legacy formats are only read here so existing accounts keep working; the
    caller re-hashes them with :func:`hash_password` after a successful login.
    """
    if not stored or given is None:
        return False
    stored = str(stored)
    if stored.startswith(f"{_PREFIX}$"):
        try:
            _, n, r, p, salt_hex, key_hex = stored.split("$")
            key = hashlib.scrypt(
                given.encode("utf-8"),
                salt=bytes.fromhex(salt_hex),
                n=int(n),
                r=int(r),
                p=int(p),
                dklen=len(bytes.fromhex(key_hex)),
            )
        except (ValueError, TypeError):
            return False
        return hmac.compare_digest(key.hex(), key_hex)
    # Legacy: unsalted SHA-256 digest, or the original plain text.
    return hmac.compare_digest(
        hashlib.sha256(given.encode("utf-8")).hexdigest(), stored
    ) or (hmac.compare_digest(stored, given))


# ---------------------------------------------------------------------------
# Password policy (one definition, shared by the UI and the server-side code)
# ---------------------------------------------------------------------------

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 256

# "%" is deliberately absent: it must not count as an accepted special
# character. Whitespace is not special either, because it is not in this set.
PASSWORD_SPECIAL_CHARS = "!@#$&*()_-+=[]{};:'\",.<>/?\\|`~^"


def _has_upper(value):
    return any(ch.isupper() for ch in value)


def _has_lower(value):
    return any(ch.islower() for ch in value)


def _has_digit(value):
    return any(ch.isdigit() for ch in value)


def _has_special(value):
    return any(ch in PASSWORD_SPECIAL_CHARS for ch in value)


#: (checklist label, test) in the order the checklist is displayed.
PASSWORD_RULES = (
    (
        f"Between {PASSWORD_MIN_LENGTH} and {PASSWORD_MAX_LENGTH} characters",
        lambda value: PASSWORD_MIN_LENGTH <= len(value) <= PASSWORD_MAX_LENGTH,
    ),
    ("At least one uppercase letter (A-Z)", _has_upper),
    ("At least one lowercase letter (a-z)", _has_lower),
    ("At least one number (0-9)", _has_digit),
    ("At least one special character except % (e.g. !@#$)", _has_special),
)

_PASSWORD_RULE_MESSAGES = (
    f"Password must be between {PASSWORD_MIN_LENGTH} and "
    f"{PASSWORD_MAX_LENGTH} characters.",
    "Password must contain at least one uppercase letter (A-Z).",
    "Password must contain at least one lowercase letter (a-z).",
    "Password must contain at least one number (0-9).",
    "Password must contain at least one special character other than % "
    "(for example !, @, #, $ or &).",
)


def password_rule_checks(password):
    """Return ``[(label, met), ...]`` for the live "Password must contain" list."""
    value = password or ""
    return [(label, bool(test(value))) for label, test in PASSWORD_RULES]


def password_strength(password):
    """Weak / Medium / Strong label. Rules still decide whether saving is allowed."""
    value = password or ""
    unmet = [label for label, met in password_rule_checks(value) if not met]
    if not value:
        return ""
    if unmet:
        return "Weak"
    length = len(value)
    if length >= 12 and (_has_special(value) and _has_digit(value)):
        return "Strong"
    return "Medium"


_COMMON_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789",
    "1234567890", "qwerty123", "qwertyuiop", "iloveyou1", "admin123",
    "letmein123", "welcome123", "fundtrack1", "fundtrack123",
}


def password_problem(password, *identity_parts):
    """Return why a new password is unacceptable, or ``None`` when it is fine.

    Rules: 8-256 characters, at least one uppercase letter, one lowercase
    letter, one number and one special character other than ``%``; not a very
    common password; not just the username or email name. The same function is
    used by the Create Account screen, password recovery and Settings, and by
    the server-side reset handler, so the rules can never drift apart.
    """
    if password is None or password == "":
        return "Enter a password."

    if " " in password:
        return "Password cannot contain spaces."

    value = password
    for (label, test), message in zip(PASSWORD_RULES, _PASSWORD_RULE_MESSAGES):
        if not test(value):
            return message

    lowered = value.lower()
    if lowered in _COMMON_PASSWORDS:
        return "That password is too common. Choose a less predictable one."
    for part in identity_parts:
        part = str(part or "").strip().lower().split("@")[0]
        if len(part) >= 4 and part == lowered:
            return "Your password cannot be the same as your username or email."
    return None


# ---------------------------------------------------------------------------
# Shared field validation (username, email, School ID)
# ---------------------------------------------------------------------------

# local part: starts and ends with a letter or digit; domain: dot-separated
# labels (letters, digits, inner hyphens) ending in a letter-only TLD.
EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9._+-]*[A-Za-z0-9])?"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}$"
)


def is_valid_email_format(value):
    """True when ``value`` has a real local part, one @ and a proper domain."""
    value = str(value or "").strip()
    return (
        0 < len(value) <= 255
        and ".." not in value
        and bool(EMAIL_PATTERN.match(value))
    )
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")
SCHOOL_ID_PATTERN = re.compile(r"^[A-Z0-9-]{2,30}$")


def clean_username(username):
    """Trim accidental surrounding spaces; the pattern rejects inner ones."""
    return str(username or "").strip()


def username_problem(username):
    """Why this username is not acceptable, or ``None``."""
    value = clean_username(username)
    if not value:
        return "Enter a username."
    if len(value) < 3:
        return "Username must be at least 3 characters."
    if len(value) > 50:
        return "Username must be 50 characters or fewer."
    if not USERNAME_PATTERN.match(value):
        return (
            "Username can contain letters, numbers, dot, dash, and underscore only."
        )
    return None


def clean_email(email):
    return str(email or "").strip().lower()


def email_problem(email):
    """Why this email address is not acceptable, or ``None``."""
    value = str(email or "").strip()
    if not value:
        return "Enter an email address."
    if len(value) > 255:
        return "Email must be 255 characters or fewer."
    if not is_valid_email_format(value):
        return "Enter a valid email address (for example name@example.com)."
    return None


def clean_school_id(school_id):
    """Uppercase the value (as the form does) and trim surrounding spaces.

    Characters such as an underscore or an inner space are deliberately kept
    so :func:`school_id_problem` can reject them with a clear message instead
    of silently saving a different value.
    """
    return str(school_id or "").strip().upper()


# ---------------------------------------------------------------------------
# Input filtering (applied while the user types or pastes)
#
# Each function returns the value with the characters that are not allowed
# removed. Callers compare ``filter_x(value) == value`` to decide whether an
# edit is acceptable, and use the return value to sanitise pasted text.
# ---------------------------------------------------------------------------


def letters_and_spaces(value):
    """Keep letters (any language) and spaces; drop numbers and symbols."""
    return "".join(ch for ch in str(value or "") if ch.isalpha() or ch == " ")


def email_characters(value):
    """Keep only characters that can appear in an email address."""
    allowed = string.ascii_letters + string.digits + "@._-+"
    return "".join(ch for ch in str(value or "") if ch in allowed)


def without_spaces(value):
    """Keep everything except the space character."""
    return str(value or "").replace(" ", "")


def school_id_problem(school_id):
    """Why this School ID is not acceptable, or ``None``.

    ``clean_school_id`` must be applied to the input first: this checks the
    value that would actually be saved.
    """
    value = str(school_id or "")
    if not value:
        return "Enter the School ID."
    if len(value) < 2:
        return "School ID must be at least 2 characters."
    if len(value) > 30:
        return "School ID must be 30 characters or fewer."
    if not SCHOOL_ID_PATTERN.match(value):
        return (
            "School ID can contain uppercase letters A-Z, numbers 0-9 and "
            "hyphens only."
        )
    return None
