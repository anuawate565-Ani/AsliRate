"""Deterministic generator for the 13 synthetic documents and offline cache (§9.12).

Uses the independent oracle (tests/reference.py), never the engine.
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from asli_rate.config import (  # noqa: E402
    CACHE_PATH,
    DOCUMENTS_DIR,
    EVIDENCE_MAX_CHARS,
    META_PATH,
    OFFERS_DIR,
    SCHEMA_VERSION,
)
from asli_rate.extract.ingest import text_sha256  # noqa: E402
from tests import reference  # noqa: E402

_LENDER_CAT_TEXT = {
    "commercial_bank": "commercial bank",
    "sfb": "small finance bank",
    "rrb": "regional rural bank",
    "local_area_bank": "local area bank",
    "ucb_tier1_2": "Tier 1/2 primary urban co-operative bank",
    "ucb_tier3": "Tier 3 primary urban co-operative bank",
    "ucb_tier4": "Tier 4 primary urban co-operative bank",
    "state_coop_bank": "State Co-operative Bank",
    "central_coop_bank": "Central Co-operative Bank",
    "nbfc_base": "NBFC Base Layer",
    "nbfc_ml": "NBFC Middle Layer",
    "nbfc_ul": "NBFC Upper Layer",
    "aifi": "All India Financial Institution",
    "card_issuer": "card issuer",
}

_PRODUCT_TEXT = {
    "personal_loan": "personal loan",
    "nbfc_personal": "NBFC personal loan",
    "gold_loan": "gold loan",
    "bnpl": "buy-now-pay-later (BNPL)",
    "card_emi": "credit-card EMI",
    "home_loan": "home loan",
    "other": "other loan product",
}

_RATE_TYPE_TEXT = {
    "fixed": "fixed",
    "floating": "floating",
    "dual": "dual (special-rate)",
}

_BASIS_TEXT = {
    "reducing": "a reducing balance",
    "flat": "a flat rate",
    "bullet": "a bullet (interest-only) structure",
}

_BORROWER_TEXT = {
    "individual": "an individual",
    "mse": "a micro or small enterprise (MSE)",
    "non_individual": "a non-individual entity",
}

_PURPOSE_TEXT = {
    "business": "business",
    "non_business": "non-business (personal)",
}

_MORA_TEXT = {
    "pay": "paid",
    "capitalize": "added to the balance",
    "waived": "waived",
}

_TIMING_TEXT = {
    "upfront_deducted": "deducted upfront from disbursal",
    "financed": "financed into the loan",
    "recurring": "recurring",
}


def _trim(s: str) -> str:
    return s[:EVIDENCE_MAX_CHARS]


def _add_line(lines: list[str], evidence: dict[str, dict], path: str | list[str], text: str) -> None:
    line = text.strip()
    lines.append(line)
    q = _trim(line)
    if isinstance(path, list):
        for p in path:
            evidence[p] = {"quote": q, "page": 1}
    else:
        evidence[path] = {"quote": q, "page": 1}


def render_one(stem: str, raw: dict, fmeta: dict) -> tuple[str, dict]:
    lines: list[str] = [
        "Synthetic sample — Demonstration document only. Not a real lender offer.",
        f"Lender: {raw['lender_name']}",
    ]
    evidence: dict[str, dict] = {}
    overrides = fmeta.get("printed_overrides") or {}

    _add_line(
        lines,
        evidence,
        "lender_category",
        f"Lender category: {_LENDER_CAT_TEXT[raw['lender_category']]}.",
    )
    _add_line(
        lines,
        evidence,
        "product_type",
        f"Product type: {_PRODUCT_TEXT[raw['product_type']]}.",
    )
    _add_line(
        lines,
        evidence,
        "facility_type",
        "This facility is a term loan.",
    )
    _add_line(
        lines,
        evidence,
        "borrower_type",
        f"The borrower is {_BORROWER_TEXT[raw['borrower_type']]}.",
    )
    _add_line(
        lines,
        evidence,
        "loan_purpose",
        f"The loan purpose is {_PURPOSE_TEXT[raw['loan_purpose']]}.",
    )
    _add_line(
        lines,
        evidence,
        "disbursement_mode",
        "The amount is disbursed in one disbursement.",
    )
    _add_line(
        lines,
        evidence,
        "repayment_frequency",
        "Repayments are monthly instalments.",
    )
    _add_line(
        lines,
        evidence,
        "renewal_status",
        "The facility is not renewed after sanction.",
    )
    _add_line(
        lines,
        evidence,
        "principal_rs",
        f"Sanctioned loan principal: Rs {raw['principal_rs']}",
    )
    _add_line(
        lines,
        evidence,
        "tenure_months",
        f"Loan tenure: {raw['tenure_months']} months.",
    )
    _add_line(
        lines,
        evidence,
        "sanction_date",
        f"Sanction date: {raw['sanction_date']}",
    )
    _add_line(
        lines,
        evidence,
        "first_emi_date",
        f"First EMI due date: {raw['first_emi_date']}",
    )

    rate = raw["rate"]
    _add_line(
        lines,
        evidence,
        "rate.headline_pct",
        f"Advertised interest rate: {rate['headline_pct']}% p.a.",
    )
    _add_line(
        lines,
        evidence,
        "rate.basis",
        f"Interest is calculated on {_BASIS_TEXT[rate['basis']]}.",
    )
    _add_line(
        lines,
        evidence,
        "rate.rate_type",
        f"The interest rate is {_RATE_TYPE_TEXT[rate['rate_type']]}.",
    )
    if rate.get("promo_or_step_clause") and rate.get("reset_clause_text"):
        _add_line(lines, evidence, "rate.promo_or_step_clause", rate["reset_clause_text"])

    mora = raw.get("moratorium") or {}
    if mora.get("months", 0) > 0:
        _add_line(
            lines,
            evidence,
            "moratorium.months",
            f"Moratorium period: {mora['months']} months.",
        )
        _add_line(
            lines,
            evidence,
            "moratorium.treatment",
            f"During the moratorium, interest is {_MORA_TEXT[mora['treatment']]}.",
        )

    for i, ch in enumerate(raw.get("charges") or []):
        label = ch.get("label_text") or ch["kind"].replace("_", " ")
        amt_str = (
            f"Rs {ch['amount_rs']}"
            if ch.get("amount_rs") is not None
            else f"{ch['amount_pct']}% of principal"
        )
        amt_path = f"charges.{i}.amount_rs" if ch.get("amount_rs") is not None else f"charges.{i}.amount_pct"
        _add_line(
            lines,
            evidence,
            [f"charges.{i}.timing", amt_path],
            f"Charge ({label}): {amt_str}, {_TIMING_TEXT[ch['timing']]}.",
        )
        tx = ch.get("tax") or {"status": "not_stated"}
        if tx["status"] == "rate_stated":
            _add_line(
                lines,
                evidence,
                f"charges.{i}.tax.rate_pct",
                f"GST applicable on {label}: {tx['rate_pct']}%.",
            )
        elif tx["status"] == "not_applicable":
            lines.append(f"No tax applies to {label}.")
        if ch["kind"] == "insurance" and ch.get("optional") is None:
            lines.append("The document does not state whether this insurance is optional or mandatory.")

    if raw.get("auction_on_default"):
        _add_line(
            lines,
            evidence,
            "auction_on_default",
            "Collateral gold may be auctioned on default after due notice.",
        )

    pen = raw.get("penalties") or {}
    if pen.get("bounce_charge_rs") is not None:
        _add_line(
            lines,
            evidence,
            "penalties.bounce_charge_rs",
            f"Bounce charge per event: Rs {pen['bounce_charge_rs']}",
        )
    if pen.get("late_charge_pct_per_month") is not None:
        if pen.get("late_charge_rs") == "0.00":
            _add_line(
                lines,
                evidence,
                ["penalties.late_charge_pct_per_month", "penalties.late_charge_rs"],
                f"Late payment charge: {pen['late_charge_pct_per_month']}% per month (percentage-only; no separate fixed late fee applies).",
            )
        else:
            _add_line(
                lines,
                evidence,
                "penalties.late_charge_pct_per_month",
                f"Late payment charge: {pen['late_charge_pct_per_month']}% per month.",
            )
    if pen.get("prepayment_charge_pct") is not None:
        _add_line(
            lines,
            evidence,
            ["penalties.prepayment_charge_pct", "penalties.prepayment_charge_basis"],
            f"Prepayment charge: {pen['prepayment_charge_pct']}% of the amount prepaid.",
        )
    if pen.get("prepayment_lockin_months") is not None:
        _add_line(
            lines,
            evidence,
            "penalties.prepayment_lockin_months",
            f"Prepayment lock-in period: {pen['prepayment_lockin_months']} months.",
        )

    # Printed stated figures from independent oracle + meta.json overrides
    stated: dict[str, str] = {}
    if not rate.get("promo_or_step_clause"):
        oracle = reference.compute_offer(raw, scenario=fmeta.get("scenario"))
        net_val = overrides.get("net_disbursal_rs", oracle["net_disbursal"])
        gst_val = overrides.get("gst_rs", oracle["gst_rs"])
        tot_val = overrides.get("total_repayable_rs", oracle["total_repayable"])
        int_val = overrides.get("total_interest_rs", oracle["interest_rs"])

        stated["net_disbursal_rs"] = net_val
        _add_line(lines, evidence, "stated.net_disbursal_rs", f"Printed net disbursal: Rs {net_val}")

        if Decimal(gst_val) > Decimal("0") or "gst_rs" in overrides:
            stated["gst_rs"] = gst_val
            _add_line(lines, evidence, "stated.gst_rs", f"Printed GST total: Rs {gst_val}")

        if raw["rate"]["basis"] in ("reducing", "flat") and mora.get("months", 0) == 0:
            emi_val = overrides.get("emi_rs", oracle["regular_emi"])
            stated["emi_rs"] = emi_val
            _add_line(lines, evidence, "stated.emi_rs", f"Printed EMI: Rs {emi_val}")

        stated["total_repayable_rs"] = tot_val
        _add_line(lines, evidence, "stated.total_repayable_rs", f"Total Amount to be Paid: Rs {tot_val}")

        stated["total_interest_rs"] = int_val
        _add_line(lines, evidence, "stated.total_interest_rs", f"Total interest printed: Rs {int_val}")

        if "apr_pct" in overrides:
            stated["apr_pct"] = overrides["apr_pct"]
            _add_line(lines, evidence, "stated.apr_pct", f"Printed APR: {overrides['apr_pct']}%")

    doc_text = "\n".join(lines) + "\n"

    # Envelope offer excludes service/user-owned offer_id, source, stress
    env_offer = {k: v for k, v in raw.items() if k not in ("offer_id", "source", "stress")}
    if stated:
        env_offer["stated"] = stated

    confidence = {k: 1.0 for k in evidence}
    envelope = {
        "schema_version": SCHEMA_VERSION,
        "offer": env_offer,
        "evidence": evidence,
        "model_confidence": confidence,
    }
    return doc_text, envelope


def main() -> int:
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)

    cache: dict[str, dict] = {}
    for stem in sorted(meta["fixtures"].keys()):
        raw = json.loads((OFFERS_DIR / f"{stem}.json").read_text(encoding="utf-8"))
        fmeta = meta["fixtures"][stem]
        doc_text, envelope = render_one(stem, raw, fmeta)
        (DOCUMENTS_DIR / f"{stem}.txt").write_text(doc_text, encoding="utf-8")
        sha = text_sha256(doc_text)
        cache[sha] = {
            "fixture": stem,
            "envelope": envelope,
            "generated_by": "render_fixtures",
        }

    CACHE_PATH.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(cache)} synthetic documents and cache at {CACHE_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
