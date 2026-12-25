"""Pure schedule builders and flat-to-reducing conversion (§7.2, §10.1, §10.2)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from asli_rate.constants import (
    DECIMAL_CONTEXT_PRECISION,
    FLAT_RATE_BRACKET_TOLERANCE,
    FLAT_RATE_MAX_ITERATIONS,
)
from asli_rate.domain.enums import Basis, MoratoriumTreatment, UnsupportedCode
from asli_rate.domain.schemas import Offer, ScheduleRow
from asli_rate.engine.charges import amortised_principal
from asli_rate.engine.dates import due_date
from asli_rate.engine.errors import ScheduleError, UnsupportedStructure
from asli_rate.engine.money import q2

_ZERO = Decimal("0")
_ZERO_RS = Decimal("0.00")
_ONE = Decimal("1")
_TWELVE_HUNDRED = Decimal("1200")

SchedulePath = Literal["advertised", "structure", "credit"]


def _annuity(i: Decimal, n: int) -> Decimal:
    if i == _ZERO:
        return Decimal(n)
    return (_ONE - (_ONE + i) ** (-n)) / i


def equivalent_monthly_rate(flat_pct: Decimal, n: int) -> Decimal:
    """Solve for monthly reducing rate equivalent to a flat quote (§7.2).

    Canonical bracket [0, E], Decimal context precision DECIMAL_CONTEXT_PRECISION,
    stops only when hi - lo <= FLAT_RATE_BRACKET_TOLERANCE.
    """
    if n < 1:
        raise ScheduleError("INVALID_SCHEDULE", "tenure must be >= 1")
    if flat_pct < _ZERO:
        raise ScheduleError("INVALID_SCHEDULE", "flat rate must be non-negative")
    if flat_pct == _ZERO:
        return _ZERO

    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        n_dec = Decimal(n)
        unit_emi = (_ONE + flat_pct * n_dec / _TWELVE_HUNDRED) / n_dec
        if n == 1:
            return unit_emi - _ONE
        target = _ONE / unit_emi
        lo = _ZERO
        hi = unit_emi
        for _ in range(FLAT_RATE_MAX_ITERATIONS):
            mid = (lo + hi) / Decimal("2")
            g = _annuity(mid, n) - target
            if g > _ZERO:
                lo = mid
            else:
                hi = mid
            if hi - lo <= FLAT_RATE_BRACKET_TOLERANCE:
                return (lo + hi) / Decimal("2")
        raise ScheduleError("FLAT_RATE_NO_CONVERGENCE", "flat-rate conversion did not converge")


def emi(balance: Decimal, monthly_rate: Decimal, periods: int) -> Decimal:
    """Paise-rounded regular EMI over `periods` amortising months."""
    if periods < 1:
        raise ScheduleError("INVALID_SCHEDULE", "amortising periods must be >= 1")
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        if monthly_rate == _ZERO:
            return q2(balance / Decimal(periods))
        denom = _ONE - (_ONE + monthly_rate) ** (-periods)
        return q2(balance * monthly_rate / denom)


def is_paise_amortising_feasible(balance: Decimal, monthly_rate: Decimal, periods: int) -> bool:
    """First-period paise-feasibility gate (§7.2).

    Returns False when monthly_rate > 0 and regular_emi <= first-period interest.
    """
    if monthly_rate == _ZERO:
        return True
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        reg_emi = emi(balance, monthly_rate, periods)
        first_interest = q2(balance * monthly_rate)
        return reg_emi > first_interest


def _month0_row(opening: Decimal) -> ScheduleRow:
    return ScheduleRow(
        month=0,
        due_date=None,
        opening_rs=opening,
        interest_rs=_ZERO_RS,
        principal_rs=_ZERO_RS,
        pay_rs=_ZERO_RS,
        event_rs=_ZERO_RS,
        closing_rs=opening,
    )


def bullet_rows(
    base_principal: Decimal,
    headline_pct: Decimal,
    n: int,
    first_emi_date: date,
) -> list[ScheduleRow]:
    """Interest-only monthly schedule with full principal repaid at maturity (§7.2)."""
    rows: list[ScheduleRow] = [_month0_row(q2(base_principal))]
    bal = q2(base_principal)
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        monthly_rate = headline_pct / _TWELVE_HUNDRED
        for k in range(1, n + 1):
            d_date = due_date(first_emi_date, k)
            interest = q2(bal * monthly_rate)
            if k < n:
                principal_paid = _ZERO_RS
                closing = bal
            else:
                principal_paid = bal
                closing = _ZERO_RS
            pay = q2(interest + principal_paid)
            rows.append(
                ScheduleRow(
                    month=k,
                    due_date=d_date,
                    opening_rs=bal,
                    interest_rs=interest,
                    principal_rs=principal_paid,
                    pay_rs=pay,
                    event_rs=_ZERO_RS,
                    closing_rs=closing,
                )
            )
            bal = closing
    return rows


def _reducing_rows(
    base_principal: Decimal,
    monthly_rate: Decimal,
    n: int,
    m: int,
    treatment: MoratoriumTreatment,
    first_emi_date: date,
) -> tuple[list[ScheduleRow], Decimal]:
    """Build a reducing-balance schedule with optional pay/capitalize moratorium.

    Returns (rows including month 0, capitalised_interest_total).
    """
    rows: list[ScheduleRow] = [_month0_row(q2(base_principal))]
    bal = q2(base_principal)
    cap_interest = _ZERO_RS

    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        # Moratorium phase: months 1..m
        for k in range(1, m + 1):
            d_date = due_date(first_emi_date, k)
            interest = q2(bal * monthly_rate)
            if treatment == MoratoriumTreatment.PAY:
                rows.append(
                    ScheduleRow(
                        month=k,
                        due_date=d_date,
                        opening_rs=bal,
                        interest_rs=interest,
                        principal_rs=_ZERO_RS,
                        pay_rs=interest,
                        event_rs=_ZERO_RS,
                        closing_rs=bal,
                    )
                )
            elif treatment == MoratoriumTreatment.CAPITALIZE:
                closing = q2(bal + interest)
                cap_interest = q2(cap_interest + interest)
                rows.append(
                    ScheduleRow(
                        month=k,
                        due_date=d_date,
                        opening_rs=bal,
                        interest_rs=interest,
                        principal_rs=_ZERO_RS,
                        pay_rs=_ZERO_RS,
                        event_rs=_ZERO_RS,
                        closing_rs=closing,
                    )
                )
                bal = closing
            else:
                raise UnsupportedStructure(
                    UnsupportedCode.UNSUPPORTED_UNKNOWN_MORATORIUM_TREATMENT,
                    path="moratorium.treatment",
                )

        # Amortising phase: months m+1..n
        amort_periods = n - m
        if amort_periods < 1:
            raise ScheduleError("INVALID_SCHEDULE", "amortising periods must be >= 1")
        if not is_paise_amortising_feasible(bal, monthly_rate, amort_periods):
            raise UnsupportedStructure(
                UnsupportedCode.UNSUPPORTED_NON_AMORTISING_SCHEDULE,
                path="rate.headline_pct",
                message="Regular instalment after paise rounding does not exceed first-period interest.",
            )
        reg_emi = emi(bal, monthly_rate, amort_periods)

        for k in range(m + 1, n + 1):
            d_date = due_date(first_emi_date, k)
            if bal == _ZERO_RS:
                rows.append(
                    ScheduleRow(
                        month=k,
                        due_date=d_date,
                        opening_rs=_ZERO_RS,
                        interest_rs=_ZERO_RS,
                        principal_rs=_ZERO_RS,
                        pay_rs=_ZERO_RS,
                        event_rs=_ZERO_RS,
                        closing_rs=_ZERO_RS,
                    )
                )
                continue

            interest = q2(bal * monthly_rate)
            if k < n:
                principal_paid = min(bal, max(_ZERO_RS, q2(reg_emi - interest)))
                pay = q2(interest + principal_paid)
                closing = _ZERO_RS if principal_paid == bal else q2(bal - principal_paid)
            else:
                principal_paid = bal
                pay = q2(interest + bal)
                closing = _ZERO_RS

            rows.append(
                ScheduleRow(
                    month=k,
                    due_date=d_date,
                    opening_rs=bal,
                    interest_rs=interest,
                    principal_rs=principal_paid,
                    pay_rs=pay,
                    event_rs=_ZERO_RS,
                    closing_rs=closing,
                )
            )
            bal = closing

    return rows, cap_interest


def compute_regular_emi(offer: Offer, *, flat_i: Decimal | None = None) -> Decimal:
    """Compute the regular amortising credit-path EMI for R6 reconciliation."""
    n = offer.tenure_months
    m = offer.moratorium.months
    base = amortised_principal(offer)
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        if offer.rate.basis == Basis.FLAT:
            monthly_rate = flat_i if flat_i is not None else equivalent_monthly_rate(offer.rate.headline_pct, n)
        elif offer.rate.basis == Basis.REDUCING:
            monthly_rate = offer.rate.headline_pct / _TWELVE_HUNDRED
        else:
            raise ScheduleError("INVALID_SCHEDULE", "regular EMI undefined for non-amortising basis")
        bal = base
        for _ in range(m):
            if offer.moratorium.treatment == MoratoriumTreatment.CAPITALIZE:
                bal = q2(bal + q2(bal * monthly_rate))
        amort_periods = n - m
        if not is_paise_amortising_feasible(bal, monthly_rate, amort_periods):
            raise UnsupportedStructure(
                UnsupportedCode.UNSUPPORTED_NON_AMORTISING_SCHEDULE,
                path="rate.headline_pct",
                message="Regular instalment after paise rounding does not exceed first-period interest.",
            )
        return emi(bal, monthly_rate, amort_periods)


def build_schedule_with_meta(
    offer: Offer,
    path: SchedulePath,
    *,
    flat_i: Decimal | None = None,
    moratorium_months_override: int | None = None,
) -> tuple[list[ScheduleRow], Decimal]:
    """Build schedule for the given path and return (rows, capitalised_interest)."""
    n = offer.tenure_months
    basis = offer.rate.basis
    if basis == Basis.UNKNOWN:
        raise UnsupportedStructure(UnsupportedCode.UNSUPPORTED_UNKNOWN_RATE_BASIS, path="rate.basis")

    if path == "advertised":
        base = q2(offer.principal_rs)
        m = 0
        treatment = MoratoriumTreatment.UNKNOWN
        if basis == Basis.BULLET:
            return bullet_rows(base, offer.rate.headline_pct, n, offer.first_emi_date), _ZERO_RS
        with localcontext() as ctx:
            ctx.prec = DECIMAL_CONTEXT_PRECISION
            monthly_rate = offer.rate.headline_pct / _TWELVE_HUNDRED
            return _reducing_rows(base, monthly_rate, n, m, treatment, offer.first_emi_date)

    base = q2(offer.principal_rs) if path == "structure" else amortised_principal(offer)
    m = offer.moratorium.months if moratorium_months_override is None else moratorium_months_override
    treatment = offer.moratorium.treatment

    if basis == Basis.BULLET:
        if m > 0:
            raise UnsupportedStructure(
                UnsupportedCode.UNSUPPORTED_BULLET_WITH_MORATORIUM,
                path="moratorium.months",
            )
        return bullet_rows(base, offer.rate.headline_pct, n, offer.first_emi_date), _ZERO_RS

    if basis == Basis.FLAT:
        if m > 0:
            raise UnsupportedStructure(
                UnsupportedCode.UNSUPPORTED_FLAT_WITH_MORATORIUM,
                path="moratorium.months",
            )
        monthly_rate = flat_i if flat_i is not None else equivalent_monthly_rate(offer.rate.headline_pct, n)
        return _reducing_rows(base, monthly_rate, n, 0, MoratoriumTreatment.UNKNOWN, offer.first_emi_date)

    # Reducing basis
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        monthly_rate = offer.rate.headline_pct / _TWELVE_HUNDRED
        return _reducing_rows(base, monthly_rate, n, m, treatment, offer.first_emi_date)


def build_schedule(
    offer: Offer,
    path: SchedulePath,
    *,
    flat_i: Decimal | None = None,
    moratorium_months_override: int | None = None,
) -> list[ScheduleRow]:
    """Build schedule rows (month 0..n) for advertised, structure, or credit path."""
    rows, _ = build_schedule_with_meta(
        offer,
        path,
        flat_i=flat_i,
        moratorium_months_override=moratorium_months_override,
    )
    return rows
