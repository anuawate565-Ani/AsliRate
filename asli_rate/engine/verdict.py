"""Educational verdict classifier (§10.9)."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from asli_rate.constants import EXCESS_AMBER_PP, EXCESS_RED_PP
from asli_rate.domain.enums import Severity, Verdict
from asli_rate.domain.schemas import Flag


def classify(flags: Sequence[Flag], excess_pp: Decimal) -> Verdict:
    """Classify offer as RED, AMBER, or GREEN using §10.9 educational heuristics.

    Only `red`, `amber` flags and `excess_pp` thresholds count.
    """
    has_red = any(f.severity == Severity.RED for f in flags)
    has_amber = any(f.severity == Severity.AMBER for f in flags)

    if excess_pp >= EXCESS_RED_PP or has_red:
        verdict = Verdict.RED
    elif excess_pp >= EXCESS_AMBER_PP or has_amber:
        verdict = Verdict.AMBER
    else:
        verdict = Verdict.GREEN

    if verdict == Verdict.RED and not (has_red or excess_pp >= EXCESS_RED_PP):
        raise ValueError("verdict unexplained")
    if verdict == Verdict.AMBER and not (has_amber or excess_pp >= EXCESS_AMBER_PP):
        raise ValueError("verdict unexplained")
    return verdict
