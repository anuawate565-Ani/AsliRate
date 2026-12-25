"""Single canonical implementation of charges, tax, and net disbursal (§7.5, §8.5)."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from asli_rate.domain.enums import ChargeKind, ChargeTiming, TaxStatus
from asli_rate.domain.schemas import Charge, Offer
from asli_rate.engine.money import q2

_ZERO = Decimal("0.00")
_HUNDRED = Decimal("100")


def amount(charge: Charge, principal_rs: Decimal) -> Decimal:
    """Pre-tax charge amount; percentages are always of sanctioned principal."""
    if charge.amount_rs is not None:
        return q2(charge.amount_rs)
    if charge.amount_pct is not None:
        return q2(charge.amount_pct * principal_rs / _HUNDRED)
    raise ValueError("charge has neither amount_rs nor amount_pct")


def tax(charge: Charge, principal_rs: Decimal) -> Decimal:
    """Disclosed tax on a charge per §7.5. Never assumes a default tax rate."""
    status = charge.tax.status
    if status == TaxStatus.RATE_STATED:
        assert charge.tax.rate_pct is not None
        return q2(charge.tax.rate_pct / _HUNDRED * amount(charge, principal_rs))
    return _ZERO


def charge_total(charge: Charge, principal_rs: Decimal) -> Decimal:
    return q2(amount(charge, principal_rs) + tax(charge, principal_rs))


def pre_tax_charge_total(offer: Offer) -> Decimal:
    total = _ZERO
    for c in offer.charges:
        total += amount(c, offer.principal_rs)
    return q2(total)


def upfront_total(offer: Offer) -> Decimal:
    total = _ZERO
    for c in offer.charges:
        if c.timing == ChargeTiming.UPFRONT_DEDUCTED:
            total += charge_total(c, offer.principal_rs)
    return q2(total)


def financed_total(offer: Offer) -> Decimal:
    total = _ZERO
    for c in offer.charges:
        if c.timing == ChargeTiming.FINANCED:
            total += charge_total(c, offer.principal_rs)
    return q2(total)


def gst_total(offer: Offer) -> Decimal:
    total = _ZERO
    for c in offer.charges:
        total += tax(c, offer.principal_rs)
    return q2(total)


def insurance_total(offer: Offer) -> Decimal:
    total = _ZERO
    for c in offer.charges:
        if c.kind == ChargeKind.INSURANCE:
            total += charge_total(c, offer.principal_rs)
    return q2(total)


def net_disbursal(offer: Offer) -> Decimal:
    return q2(offer.principal_rs - upfront_total(offer))


def amortised_principal(offer: Offer) -> Decimal:
    return q2(offer.principal_rs + financed_total(offer))


def without_charge(offer: Offer, idx: int) -> Offer:
    """Return a validated Offer with the single charge at idx removed."""
    remaining = [c for i, c in enumerate(offer.charges) if i != idx]
    data = offer.model_dump(mode="python")
    data["charges"] = [c.model_dump(mode="python") for c in remaining]
    return Offer.model_validate(data)


def without_charges(offer: Offer, indices: Iterable[int]) -> Offer:
    """Return a validated Offer with all charges in indices removed together."""
    drop = set(indices)
    remaining = [c for i, c in enumerate(offer.charges) if i not in drop]
    data = offer.model_dump(mode="python")
    data["charges"] = [c.model_dump(mode="python") for c in remaining]
    return Offer.model_validate(data)
