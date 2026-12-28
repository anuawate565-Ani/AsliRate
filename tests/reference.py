"""Independent Decimal oracle for AsliRate (§12.4).

MUST NOT import anything from asli_rate.
Uses its own closed-form EMI, amortisation loop, flat-rate bisection,
and monthly-IRR bisection with plain Decimal arithmetic.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, localcontext

_D2 = Decimal("0.01")
_D4 = Decimal("0.0001")
_PREC = 60


def _r2(x: Decimal) -> Decimal:
    return x.quantize(_D2, rounding=ROUND_HALF_UP)


def _r4(x: Decimal) -> Decimal:
    return x.quantize(_D4, rounding=ROUND_HALF_UP)


def _oracle_solve_flat(flat_pct: Decimal, n: int) -> Decimal:
    if flat_pct == 0:
        return Decimal("0")
    with localcontext() as ctx:
        ctx.prec = _PREC
        e = (Decimal("1") + (flat_pct * Decimal(n)) / Decimal("1200")) / Decimal(n)
        if n == 1:
            return e - Decimal("1")
        inv_e = Decimal("1") / e
        lo = Decimal("0")
        hi = e
        for _ in range(250):
            mid = (lo + hi) / Decimal("2")
            pv = (Decimal("1") - (Decimal("1") + mid) ** (-n)) / mid
            if pv > inv_e:
                lo = mid
            else:
                hi = mid
            if hi - lo <= Decimal("1e-18"):
                break
        return (lo + hi) / Decimal("2")


def _oracle_emi(b: Decimal, r: Decimal, length: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = _PREC
        if r == 0:
            return _r2(b / Decimal(length))
        pow_val = (Decimal("1") + r) ** length
        return _r2(b * r * pow_val / (pow_val - Decimal("1")))


def _oracle_schedule(
    principal: Decimal,
    basis: str,
    headline_pct: Decimal,
    n: int,
    mora_months: int,
    mora_treat: str,
    flat_i: Decimal | None = None,
) -> tuple[list[Decimal], Decimal]:
    """Return (monthly payments k=1..n, regular_emi)."""
    with localcontext() as ctx:
        ctx.prec = _PREC
        bal = _r2(principal)
        if basis == "bullet":
            mr = headline_pct / Decimal("1200")
            interest = _r2(bal * mr)
            pays = [interest] * (n - 1) + [_r2(interest + bal)]
            return pays, interest

        mr = flat_i if basis == "flat" and flat_i is not None else headline_pct / Decimal("1200")
        pays: list[Decimal] = []
        for _ in range(mora_months):
            intr = _r2(bal * mr)
            if mora_treat == "pay":
                pays.append(intr)
            elif mora_treat == "capitalize":
                bal = _r2(bal + intr)
                pays.append(Decimal("0.00"))
            else:
                raise ValueError(f"unsupported moratorium treatment: {mora_treat}")

        amort_len = n - mora_months
        reg = _oracle_emi(bal, mr, amort_len)
        for idx in range(amort_len):
            is_last = idx == amort_len - 1
            if bal == 0:
                pays.append(Decimal("0.00"))
                continue
            intr = _r2(bal * mr)
            if is_last:
                pays.append(_r2(intr + bal))
                bal = Decimal("0.00")
            else:
                princ = min(bal, max(Decimal("0.00"), _r2(reg - intr)))
                pays.append(_r2(intr + princ))
                bal = _r2(bal - princ)
        return pays, reg


def _oracle_irr(net: Decimal, pays: list[Decimal]) -> Decimal:
    total = sum(pays, Decimal("0.00"))
    if total == net:
        return Decimal("0")
    if total < net:
        raise ValueError("negative IRR")
    with localcontext() as ctx:
        ctx.prec = _PREC

        def f(r: Decimal) -> Decimal:
            acc = net
            denom = Decimal("1")
            step = Decimal("1") + r
            for p in pays:
                denom *= step
                acc -= p / denom
            return acc

        lo = Decimal("0")
        hi = Decimal("5") / Decimal("6")
        if f(hi) < 0:
            raise ValueError("IRR above 1000%")
        for _ in range(250):
            mid = (lo + hi) / Decimal("2")
            if f(mid) < 0:
                lo = mid
            else:
                hi = mid
            if hi - lo <= Decimal("1e-16"):
                break
        return (lo + hi) / Decimal("2")


def compute_offer(raw: dict, scenario: dict | None = None) -> dict:
    """Independently compute all oracle figures from raw offer JSON."""
    p = _r2(Decimal(raw["principal_rs"]))
    n = int(raw["tenure_months"])
    rate = raw["rate"]
    headline = _r2(Decimal(rate["headline_pct"]))
    basis = rate["basis"]
    mora = raw.get("moratorium") or {}
    m = int(mora.get("months", 0))
    m_treat = mora.get("treatment", "unknown")

    upfront = Decimal("0.00")
    financed = Decimal("0.00")
    gst = Decimal("0.00")
    for ch in raw.get("charges") or []:
        if ch.get("amount_rs") is not None:
            amt = _r2(Decimal(ch["amount_rs"]))
        else:
            amt = _r2(Decimal(ch["amount_pct"]) * p / Decimal("100"))
        tx_info = ch.get("tax") or {"status": "not_stated"}
        if tx_info.get("status") == "rate_stated":
            tx = _r2(Decimal(tx_info["rate_pct"]) * amt / Decimal("100"))
        else:
            tx = Decimal("0.00")
        gst = _r2(gst + tx)
        total_ch = _r2(amt + tx)
        if ch["timing"] == "upfront_deducted":
            upfront = _r2(upfront + total_ch)
        elif ch["timing"] == "financed":
            financed = _r2(financed + total_ch)

    net = _r2(p - upfront)
    amort_p = _r2(p + financed)

    flat_i = _oracle_solve_flat(headline, n) if basis == "flat" else None

    adv_pays, _ = _oracle_schedule(p, "bullet" if basis == "bullet" else "reducing", headline, n, 0, "unknown")
    str_pays, _ = _oracle_schedule(p, basis, headline, n, m, m_treat, flat_i=flat_i)
    crd_pays, reg_emi = _oracle_schedule(amort_p, basis, headline, n, m, m_treat, flat_i=flat_i)

    total_repayable = _r2(sum(crd_pays, Decimal("0.00")))
    interest_rs = _r2(total_repayable - amort_p)
    all_in_cost = _r2(total_repayable - net)
    cost_advertised = _r2(sum(adv_pays, Decimal("0.00")) - p)
    cost_structure = _r2(sum(str_pays, Decimal("0.00")) - p)
    structure_effect = _r2(cost_structure - cost_advertised)
    addon_effect = _r2(all_in_cost - cost_structure)

    r_crd = _oracle_irr(net, crd_pays)
    with localcontext() as ctx:
        ctx.prec = _PREC
        apr_pct = _r4(Decimal("1200") * r_crd)
        eff_pct = _r4(((Decimal("1") + r_crd) ** 12 - Decimal("1")) * Decimal("100"))

    out: dict = {
        "net_disbursal": str(net),
        "regular_emi": str(reg_emi),
        "total_repayable": str(total_repayable),
        "interest_rs": str(interest_rs),
        "gst_rs": str(gst),
        "cost_advertised": str(cost_advertised),
        "cost_structure": str(cost_structure),
        "all_in_cost": str(all_in_cost),
        "structure_effect": str(structure_effect),
        "addon_effect": str(addon_effect),
        "asli_rate_apr_estimate_pct": str(apr_pct),
        "effective_annual_pct": str(eff_pct),
        "clean_loan_rate_reference_pct": str(_r4(headline)),
    }

    if m > 0 and m_treat == "capitalize":
        cf_pays, _ = _oracle_schedule(amort_p, basis, headline, n, 0, "unknown", flat_i=flat_i)
        r_cf = _oracle_irr(net, cf_pays)
        with localcontext() as ctx:
            ctx.prec = _PREC
            out["moratorium_apr_impact_pp"] = str(_r4(Decimal("1200") * (r_crd - r_cf)))

    if scenario and (scenario.get("bounces", 0) > 0 or scenario.get("late_months", 0) > 0):
        pen = raw.get("penalties") or {}
        bounces = int(scenario.get("bounces", 0))
        late_months = int(scenario.get("late_months", 0))
        ev = [Decimal("0.00")] * n
        if bounces > 0:
            brs = _r2(Decimal(pen["bounce_charge_rs"]))
            for i in range(bounces):
                ev[i] = _r2(ev[i] + brs)
        if late_months > 0:
            lrs = _r2(Decimal(pen["late_charge_rs"]))
            lpct = _r2(Decimal(pen["late_charge_pct_per_month"]))
            with localcontext() as ctx:
                ctx.prec = _PREC
                lm = Decimal(late_months)
                late_ev = _r2(lm * lrs + lm * lpct / Decimal("100") * crd_pays[0])
            ev[0] = _r2(ev[0] + late_ev)
        sc_pays = [_r2(a + b) for a, b in zip(crd_pays, ev)]
        sc_cost = _r2(sum(sc_pays, Decimal("0.00")) - net)
        r_sc = _oracle_irr(net, sc_pays)
        with localcontext() as ctx:
            ctx.prec = _PREC
            sc_apr = _r4(Decimal("1200") * r_sc)
        out["scenario_cost"] = str(sc_cost)
        out["scenario_apr_pct"] = str(sc_apr)

    return out
