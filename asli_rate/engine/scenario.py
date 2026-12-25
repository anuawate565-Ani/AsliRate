"""Bounce and late-charge scenario stress calculations (§7.4, §10.1)."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, localcontext

from asli_rate.constants import DECIMAL_CONTEXT_PRECISION
from asli_rate.domain.schemas import Offer, ScenarioResult, ScheduleRow
from asli_rate.engine.apr import monthly_irr
from asli_rate.engine.errors import IrrError
from asli_rate.engine.money import q2, q4

_ZERO_RS = Decimal("0.00")
_HUNDRED = Decimal("100")
_TWELVE_HUNDRED = Decimal("1200")


def validate_scenario(offer: Offer) -> None:
    """Validate scenario bounds against the offer tenure."""
    if offer.stress.bounces > offer.tenure_months:
        raise ValueError("bounces cannot exceed tenure_months")


def scenario_events(offer: Offer, base_rows: Sequence[ScheduleRow]) -> list[Decimal]:
    """Return per-month additive fee events for months 1..n (§7.4)."""
    n = offer.tenure_months
    events = [_ZERO_RS] * n
    bounces = offer.stress.bounces
    late_months = offer.stress.late_months

    if bounces > 0:
        bounce_rs = offer.penalties.bounce_charge_rs
        if bounce_rs is None:
            raise ValueError("bounce_charge_rs required when bounces > 0")
        for idx in range(bounces):
            events[idx] = q2(events[idx] + bounce_rs)

    if late_months > 0:
        late_rs = offer.penalties.late_charge_rs
        late_pct = offer.penalties.late_charge_pct_per_month
        if late_rs is None or late_pct is None:
            raise ValueError("late_charge_rs and late_charge_pct_per_month required when late_months > 0")
        # EMI_1 is the payment of contractual instalment 1 (month 1 row)
        emi_1 = next((r.pay_rs for r in base_rows if r.month == 1), _ZERO_RS)
        with localcontext() as ctx:
            ctx.prec = DECIMAL_CONTEXT_PRECISION
            lm = Decimal(late_months)
            late_event = q2(lm * late_rs + lm * late_pct / _HUNDRED * emi_1)
        events[0] = q2(events[0] + late_event)

    return events


def scenario_metrics(
    offer: Offer,
    base_rows: Sequence[ScheduleRow],
    net_disbursal_rs: Decimal,
) -> tuple[ScenarioResult, Decimal | None]:
    """Compute scenario cost and simplified fee-load APR (§7.4).

    Returns (ScenarioResult, unrounded scenario monthly IRR or None).
    """
    bounces = offer.stress.bounces
    late_months = offer.stress.late_months
    if bounces == 0 and late_months == 0:
        return (
            ScenarioResult(
                cost_rs=None,
                apr_pct=None,
                status="not_requested",
                apr_reason=None,
                missing_inputs=[],
            ),
            None,
        )

    validate_scenario(offer)

    missing: list[str] = []
    if bounces > 0 and offer.penalties.bounce_charge_rs is None:
        missing.append("penalties.bounce_charge_rs")
    if late_months > 0:
        if offer.penalties.late_charge_rs is None:
            missing.append("penalties.late_charge_rs")
        if offer.penalties.late_charge_pct_per_month is None:
            missing.append("penalties.late_charge_pct_per_month")

    if missing:
        return (
            ScenarioResult(
                cost_rs=None,
                apr_pct=None,
                status="needs_inputs",
                apr_reason="SCENARIO_CHARGE_UNKNOWN",
                missing_inputs=missing,  # type: ignore[arg-type]
            ),
            None,
        )

    events = scenario_events(offer, base_rows)
    pays_only = [r.pay_rs for r in base_rows if r.month >= 1]
    combined_pays = [q2(p + e) for p, e in zip(pays_only, events, strict=True)]
    cost_rs = q2(sum(combined_pays, _ZERO_RS) - net_disbursal_rs)

    try:
        r_scen = monthly_irr(net_disbursal_rs, combined_pays)
    except IrrError as exc:
        if exc.code == "OUT_OF_SUPPORTED_RANGE":
            return (
                ScenarioResult(
                    cost_rs=cost_rs,
                    apr_pct=None,
                    status="out_of_supported_range",
                    apr_reason="UNSUPPORTED_APR_RANGE",
                    missing_inputs=[],
                ),
                None,
            )
        raise

    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        apr_pct = q4(_TWELVE_HUNDRED * r_scen)

    return (
        ScenarioResult(
            cost_rs=cost_rs,
            apr_pct=apr_pct,
            status="computed",
            apr_reason=None,
            missing_inputs=[],
        ),
        r_scen,
    )
