"""Logging of database failures that must not interrupt a screen."""

import sys


def log_db_error(where, error):
    """Record a database failure for diagnosis without interrupting the screen."""
    print(
        f"[FundTrack] database error in {where}: {type(error).__name__}: {error}",
        file=sys.stderr,
    )
