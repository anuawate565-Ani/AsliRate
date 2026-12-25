"""Prepayment regime classifier and regulatory applicability helpers (§6.3–6.5, §10.5)."""

from __future__ import annotations

from datetime import date

from asli_rate.constants import PREPAY_BUSINESS_SMALL_CAP_RS, PREPAY_DIRECTIONS_EFFECTIVE
from asli_rate.domain.enums import (
    BorrowerType,
    LenderCategory,
    LoanPurpose,
    PrepayRegime,
    ProductType,
    RateStatusAtPrepayment,
    RateType,
    RenewalStatus,
)
from asli_rate.domain.schemas import Offer

_PREPAY_EFFECTIVE_DATE = date.fromisoformat(PREPAY_DIRECTIONS_EFFECTIVE)

COVERED_LENDER_CATEGORIES: frozenset[LenderCategory] = frozenset(
    {
        LenderCategory.COMMERCIAL_BANK,
        LenderCategory.SFB,
        LenderCategory.RRB,
        LenderCategory.LOCAL_AREA_BANK,
        LenderCategory.UCB_TIER1_2,
        LenderCategory.UCB_TIER3,
        LenderCategory.UCB_TIER4,
        LenderCategory.STATE_COOP_BANK,
        LenderCategory.CENTRAL_COOP_BANK,
        LenderCategory.NBFC_BASE,
        LenderCategory.NBFC_ML,
        LenderCategory.NBFC_UL,
        LenderCategory.AIFI,
    }
)

GROUP_A_BUSINESS_CATEGORIES: frozenset[LenderCategory] = frozenset(
    {
        LenderCategory.COMMERCIAL_BANK,
        LenderCategory.UCB_TIER4,
        LenderCategory.NBFC_UL,
        LenderCategory.AIFI,
    }
)

GROUP_B_BUSINESS_SMALL_CATEGORIES: frozenset[LenderCategory] = frozenset(
    {
        LenderCategory.SFB,
        LenderCategory.RRB,
        LenderCategory.UCB_TIER3,
        LenderCategory.STATE_COOP_BANK,
        LenderCategory.CENTRAL_COOP_BANK,
        LenderCategory.NBFC_ML,
    }
)

REVIEW_REGIMES: frozenset[PrepayRegime] = frozenset(
    {
        PrepayRegime.PRE_2026_REVIEW,
        PrepayRegime.LENDER_CATEGORY_REVIEW,
        PrepayRegime.RATE_TYPE_REVIEW,
        PrepayRegime.RATE_STATUS_AT_PREPAYMENT_REVIEW,
        PrepayRegime.RENEWAL_STATUS_REVIEW,
        PrepayRegime.BORROWER_OR_PURPOSE_REVIEW,
        PrepayRegime.CARD_EMI_APPLICABILITY_REVIEW,
        PrepayRegime.PRODUCT_TYPE_REVIEW,
        PrepayRegime.POLICY_FLOATING_NOT_LISTED,
    }
)

NOT_PERMITTED_REGIMES: frozenset[PrepayRegime] = frozenset(
    {
        PrepayRegime.NOT_PERMITTED_INDIVIDUAL_NONBUSINESS,
        PrepayRegime.NOT_PERMITTED_BUSINESS_LISTED,
        PrepayRegime.NOT_PERMITTED_BUSINESS_SMALL,
    }
)


def is_card_emi(offer: Offer) -> bool:
    return (
        offer.product_type == ProductType.CARD_EMI
        or offer.lender_category == LenderCategory.CARD_ISSUER
    )


def effective_prepay_date(offer: Offer) -> date:
    """renewal_date when renewed, else sanction_date (§6.3)."""
    if offer.renewal_status == RenewalStatus.RENEWED and offer.renewal_date is not None:
        return offer.renewal_date
    return offer.sanction_date


def prepay_regime(offer: Offer) -> PrepayRegime:
    """Classify prepayment regime in exact §10.5 step order.

    Precondition: facility_type == "term_loan".
    """
    if offer.facility_type != "term_loan":
        raise ValueError("prepay_regime requires facility_type == term_loan")

    # Step 2: renewal status & date
    if offer.renewal_status == RenewalStatus.UNKNOWN:
        return PrepayRegime.RENEWAL_STATUS_REVIEW
    if offer.renewal_status == RenewalStatus.RENEWED and offer.renewal_date is None:
        return PrepayRegime.RENEWAL_STATUS_REVIEW

    # Step 3: card EMI / unknown product type
    if is_card_emi(offer):
        return PrepayRegime.CARD_EMI_APPLICABILITY_REVIEW
    if offer.product_type == ProductType.UNKNOWN:
        return PrepayRegime.PRODUCT_TYPE_REVIEW

    # Step 4: lender category
    if offer.lender_category == LenderCategory.UNKNOWN:
        return PrepayRegime.LENDER_CATEGORY_REVIEW

    # Step 5: rate type
    if offer.rate.rate_type == RateType.UNKNOWN:
        return PrepayRegime.RATE_TYPE_REVIEW

    # Step 6: effective rate status at prepayment
    if offer.rate.rate_type == RateType.DUAL:
        if offer.rate.prepay_rate_status_at_event == RateStatusAtPrepayment.UNKNOWN:
            return PrepayRegime.RATE_STATUS_AT_PREPAYMENT_REVIEW
        effective_fixed = offer.rate.prepay_rate_status_at_event == RateStatusAtPrepayment.FIXED
    else:
        effective_fixed = offer.rate.rate_type == RateType.FIXED

    # Step 7: effective date cutoff (never emit LEGACY_PROTECTED in v2.9.1)
    if effective_prepay_date(offer) < _PREPAY_EFFECTIVE_DATE:
        return PrepayRegime.PRE_2026_REVIEW

    # Step 8: fixed rate at prepayment
    if effective_fixed:
        return PrepayRegime.POLICY_FIXED

    # Step 9: floating rate requires known borrower_type and loan_purpose
    if offer.borrower_type == BorrowerType.UNKNOWN or offer.loan_purpose == LoanPurpose.UNKNOWN:
        return PrepayRegime.BORROWER_OR_PURPOSE_REVIEW

    # Step 10: verified 2026 floating-rate branches
    if (
        offer.borrower_type == BorrowerType.INDIVIDUAL
        and offer.loan_purpose == LoanPurpose.NON_BUSINESS
    ):
        return PrepayRegime.NOT_PERMITTED_INDIVIDUAL_NONBUSINESS

    if offer.loan_purpose == LoanPurpose.BUSINESS and offer.borrower_type in (
        BorrowerType.INDIVIDUAL,
        BorrowerType.MSE,
    ):
        if offer.lender_category in GROUP_A_BUSINESS_CATEGORIES:
            return PrepayRegime.NOT_PERMITTED_BUSINESS_LISTED
        if (
            offer.lender_category in GROUP_B_BUSINESS_SMALL_CATEGORIES
            and offer.principal_rs <= PREPAY_BUSINESS_SMALL_CAP_RS
        ):
            return PrepayRegime.NOT_PERMITTED_BUSINESS_SMALL

    return PrepayRegime.POLICY_FLOATING_NOT_LISTED


def prepay_charge_permitted(regime: PrepayRegime) -> bool | None:
    """Return False for prohibited, True for POLICY_FIXED, None for review regimes."""
    if regime in NOT_PERMITTED_REGIMES:
        return False
    if regime == PrepayRegime.POLICY_FIXED:
        return True
    return None
