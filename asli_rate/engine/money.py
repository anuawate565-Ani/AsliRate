"""Pure Decimal quantisation and Indian display formatting helpers (§7.3, §10.1, §14.8)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

_TWO_DP = Decimal("0.01")
_FOUR_DP = Decimal("0.0001")


def q2(value: Decimal) -> Decimal:
    """Quantise a Decimal to 2 decimal places using ROUND_HALF_UP."""
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def q4(value: Decimal) -> Decimal:
    """Quantise a Decimal to 4 decimal places using ROUND_HALF_UP."""
    return value.quantize(_FOUR_DP, rounding=ROUND_HALF_UP)


def _group_indian(int_part: str) -> str:
    if len(int_part) <= 3:
        return int_part
    last_three = int_part[-3:]
    rest = int_part[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last_three


def fmt_inr(value: Decimal, *, show_paise: bool = True, signed: bool = False) -> str:
    """Format a Decimal rupee amount with Indian digit grouping."""
    quantised = q2(value)
    sign = ""
    if quantised < 0:
        sign = "-"
        quantised = -quantised
    elif signed and quantised > 0:
        sign = "+"
    text = f"{quantised:f}"
    int_part, frac_part = text.split(".")
    grouped = _group_indian(int_part)
    if show_paise:
        return f"{sign}₹{grouped}.{frac_part}"
    return f"{sign}₹{grouped}"


def fmt_pct(value: Decimal, *, decimals: int = 2) -> str:
    """Format a percentage Decimal to the requested decimal places."""
    quant = Decimal("1").scaleb(-decimals)
    q = value.quantize(quant, rounding=ROUND_HALF_UP)
    return f"{q:f}%"
