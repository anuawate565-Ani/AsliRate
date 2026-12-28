"""Pure date arithmetic for monthly due dates (§7.2, §10.1)."""

from __future__ import annotations

import calendar
from datetime import date


def add_months(d: date, months: int) -> date:
    """Add months to date d, clamping day to the target month's last day."""
    total_month = (d.month - 1) + months
    year = d.year + total_month // 12
    month = total_month % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    day = min(d.day, last_day)
    return date(year, month, day)


def due_date(first_emi: date, k: int) -> date:
    """Due date for instalment k (1-indexed), anchored to first_emi.day."""
    if k < 1:
        raise ValueError("instalment index k must be >= 1")
    return add_months(first_emi, k - 1)
