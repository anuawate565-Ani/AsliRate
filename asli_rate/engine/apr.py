"""Pure Decimal IRR solver and APR measures (§7.1, §10.3)."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, localcontext
from fractions import Fraction

from asli_rate.constants import (
    DECIMAL_CONTEXT_PRECISION,
    IRR_MAX_ITERATIONS,
    IRR_RATE_BRACKET_TOLERANCE,
    MAX_ASLIRATE_APR_ESTIMATE_PCT,
)
from asli_rate.domain.schemas import Offer
from asli_rate.engine.errors import IrrError
from asli_rate.engine.money import q4

_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
_TWELVE = Decimal("12")
_HUNDRED = Decimal("100")
_TWELVE_HUNDRED = Decimal("1200")
_UPPER_MONTHLY_FRACTION = Fraction(5, 6)  # 1000% / 1200
_UPPER_DISCOUNT_FACTOR = Fraction(6, 11)  # 1 / (1 + 5/6)


def _npv(net: Decimal, pays: Sequence[Decimal], r: Decimal) -> Decimal:
    """NPV(r) = net - sum(pay_k / (1 + r)^k) under caller's Decimal context."""
    inv = _ONE / (_ONE + r)
    factor = inv
    pv = _ZERO
    for p in pays:
        pv += p * factor
        factor *= inv
    return net - pv


def monthly_irr(net: Decimal, pays: Sequence[Decimal]) -> Decimal:
    """Solve periodic monthly IRR on exact bracket [0, 5/6] using Decimal bisection (§10.3).

    Exact endpoint checks use rational arithmetic (Fraction(Decimal)).
    Stops only when hi - lo <= IRR_RATE_BRACKET_TOLERANCE.
    """
    if net <= _ZERO:
        raise IrrError("NO_BRACKET", "net disbursal must be positive")
    for p in pays:
        if p < _ZERO:
            raise IrrError("NO_BRACKET", "payments must be non-negative")

    net_f = Fraction(net)
    pays_f = [Fraction(p) for p in pays]

    # Exact endpoint r = 0: NPV(0) = net - sum(pays)
    total_pays_f = sum(pays_f, Fraction(0))
    if total_pays_f == net_f:
        return _ZERO
    if total_pays_f < net_f:
        raise IrrError("NO_BRACKET", "total repayments are below net disbursal")

    # Exact upper endpoint r = 5/6 (1000% nominal APR)
    pv_hi_f = Fraction(0)
    disc_f = _UPPER_DISCOUNT_FACTOR
    for p_f in pays_f:
        pv_hi_f += p_f * disc_f
        disc_f *= _UPPER_DISCOUNT_FACTOR
    npv_hi_f = net_f - pv_hi_f
    if npv_hi_f == 0:
        with localcontext() as ctx:
            ctx.prec = DECIMAL_CONTEXT_PRECISION
            return Decimal(5) / Decimal(6)
    if npv_hi_f < 0:
        raise IrrError("OUT_OF_SUPPORTED_RANGE", "monthly IRR exceeds supported ceiling")

    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        lo = _ZERO
        hi = MAX_ASLIRATE_APR_ESTIMATE_PCT / _TWELVE_HUNDRED
        converged = False
        for _ in range(IRR_MAX_ITERATIONS):
            mid = (lo + hi) / _TWO
            if _npv(net, pays, mid) < _ZERO:
                lo = mid
            else:
                hi = mid
            if hi - lo <= IRR_RATE_BRACKET_TOLERANCE:
                converged = True
                break
        if not converged:
            raise IrrError("NO_CONVERGENCE", "monthly IRR bisection did not converge")

        root = (lo + hi) / _TWO
        if not root.is_finite():
            raise IrrError("NO_CONVERGENCE", "non-finite IRR root")
        if _npv(net, pays, lo) > _ZERO or _npv(net, pays, hi) < _ZERO:
            raise IrrError("NO_CONVERGENCE", "IRR bracket sign invariant violated")
        if not (lo <= root <= hi):
            raise IrrError("NO_CONVERGENCE", "IRR root outside final bracket")
        return root


def asli_rate_apr_estimate(net: Decimal, pays: Sequence[Decimal]) -> Decimal:
    """q4(12 * monthly_irr * 100)."""
    r = monthly_irr(net, pays)
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        return q4(_TWELVE_HUNDRED * r)


def effective_annual(monthly_r: Decimal) -> Decimal:
    """Diagnostic compound effective annual rate: q4(((1 + r)^12 - 1) * 100)."""
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        return q4((((_ONE + monthly_r) ** 12) - _ONE) * _HUNDRED)


def clean_loan_rate_reference(offer: Offer) -> Decimal:
    """Nominal contractual reference: q4(rate.headline_pct)."""
    return q4(offer.rate.headline_pct)
