"""Budget utilization maths shared by the dashboard, planning and reports.

Money is handled with :class:`decimal.Decimal` and rounded to centavos, so a
series of additions never drifts the way floats do. Thresholds are configurable
through the environment so a school can tune them without a code change.
"""

import os
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

CENT = Decimal("0.01")


def _threshold(name, default):
    """Read a percentage from the environment, falling back to the default."""

    try:
        value = int(os.getenv(name, "").strip())
    except (TypeError, ValueError):
        return default

    return value if 1 <= value <= 200 else default


#: Utilization at or above this percentage is a warning.
WARNING_PERCENT = _threshold("FUNDTRACK_WARNING_PERCENT", 75)

#: Utilization at or above this percentage is critical.
CRITICAL_PERCENT = _threshold("FUNDTRACK_CRITICAL_PERCENT", 90)

#: Utilization at or above this percentage means the budget is fully used.
FULL_PERCENT = _threshold("FUNDTRACK_FULL_PERCENT", 100)


def money(value):
    """A Decimal rounded to centavos; unreadable input becomes zero."""

    try:
        amount = Decimal(str(value if value is not None else 0))
    except (InvalidOperation, ValueError):
        return Decimal("0.00")

    if not amount.is_finite():
        return Decimal("0.00")

    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def utilization(spent, budget):
    """Spent as a percentage of the budget, or 0 when there is no budget."""

    spent_amount, budget_amount = money(spent), money(budget)

    if budget_amount <= 0:
        return 0.0

    return float(spent_amount / budget_amount * 100)


def state(percent):
    """``(label, level)`` for a utilization percentage.

    ``level`` is one of ``ok``, ``warning``, ``critical`` or ``full``; the
    screens map it to a colour.
    """

    if percent >= FULL_PERCENT:
        return "Fully Utilized", "full"
    if percent >= CRITICAL_PERCENT:
        return "Critical", "critical"
    if percent >= WARNING_PERCENT:
        return "Warning", "warning"
    return "On Track", "ok"


def summary(budget, allocated, expenses):
    """The five monitoring figures, without double counting.

    ``expenses`` is the recorded expense total, which already includes every
    liquidation's supporting expense, so liquidations are never added again.
    """

    budget_amount = money(budget)
    allocated_amount = money(allocated)
    spent_amount = money(expenses)

    return {
        "budget": budget_amount,
        "allocated": allocated_amount,
        "expenses": spent_amount,
        "remaining": budget_amount - spent_amount,
        "utilization_percent": utilization(spent_amount, budget_amount),
    }
