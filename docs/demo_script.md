# AsliRate — Two-Minute Offline Demo Script (§19.3)

Run offline with:

```powershell
$env:ASLIRATE_OFFLINE = "1"
streamlit run ui/app.py --server.headless true --server.port 8501 -- --offline
```

| Time | On screen | Script |
|---|---|---|
| 0:00–0:15 | Sample list with "Synthetic sample" labels | "These are synthetic loan offers, labelled as such. We start with one that advertises 12%." |
| 0:15–0:35 | Load `02_nbfc_flat_insured`. Reconciliation passes | "The document's figures add up, so AsliRate can calculate." |
| 0:35–0:55 | Money cards and rate rows | "You receive ₹4,88,200. You repay ₹6,34,880. The advertised rate is 12%. The AsliRate APR estimate is 26.62%. Our monthly-period convention reproduces the published RBI HTML illustration number, but we have not verified the full RBI Annex B PDF procedure, so this is not the lender's APR." |
| 0:55–1:15 | Cost breakdown bar and cost curve | "The extra cost comes from three things the document discloses: the way the rate is quoted, the fee with its tax, and the insurance added to the loan." |
| 1:15–1:30 | Load `11_net_disbursal_mismatch`. Needs review | "The printed net amount is ₹4,90,000. The document's own terms give ₹4,88,200. AsliRate stops and asks rather than guessing." |
| 1:30–1:50 | Compare `12a_lender_reducing_fee` vs `12b_lender_flat_low_headline` | "Same amount, same tenure. The lower headline rate is associated with the higher total rupee cost in this synthetic comparison. Demo Lender A saves ₹53,742 in total cost over the loan." |
| 1:50–2:00 | Questions panel and footer | "Three questions to ask the lender, and a reminder to check the Key Facts Statement before signing." |

## Do Not Claim
- Do not claim the app is "RBI compliant", "GST compliant", certified, or legal advice.
- Do not call the AsliRate APR estimate the lender's APR or KFS.
- Do not describe the synthetic sample figures as a real borrower's loan.
