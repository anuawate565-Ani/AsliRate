# Regulatory & Method References

This document summarizes the calculation conventions and scoped regulatory references presented in the AsliRate Documentation view.

- **Engine version:** `2.9.1`
- **APR estimate convention:** `asli_rate_nominal_monthly_irr_x12_v2` (`12 × monthly IRR` of equal-monthly modelled cash flows with one disbursement).
- **Effective annual diagnostic:** `(1 + r)^12 - 1` displayed separately from nominal `12 × monthly IRR`.
- **Precision:** 50-digit local `Decimal` context, `ROUND_HALF_UP`, zero floating-point arithmetic in `asli_rate/engine/`.
- **Disclaimer:** Numerical estimates from provided terms only — not financial advice, a Key Facts Statement, lender APR, regulatory certification, or legal opinion.
- **Open items preserved from specification:** C-02, C-05, C-06, C-07, F-02, AUD-05, M-3.
