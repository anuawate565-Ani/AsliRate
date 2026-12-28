# AsliRate Demo Script (Synthetic Offline Mode)

1. Start the isolated offline demo using `.\start_demo.ps1` (or `python -m streamlit run ui/app.py --server.headless=true --server.port=8501`).
2. Open `http://127.0.0.1:8501` in a browser.
3. On the Demo Login screen, click **Use demo credentials** (`demo@aslirate.test` / `AsliRateDemo@2026`) and click **Sign in**.
4. Toggle **Dark / Light** in the header bar and confirm the theme updates consistently with zero data loss.
5. On **Analyze Loan**, click **Try Demo 02 (12% flat)** in the Quick Demo Sandbox. Observe the real deterministic result (`26.62%` nominal `12 × monthly IRR` APR estimate vs `12.00%` stated flat rate).
6. Open **Breakdown & explain** and click **Explain in simple words**.
7. Click **Ask about this offer** and ask *"What is the processing fee and GST?"*, then *"What is the foreign currency exchange fee?"* to observe honest grounded refusal.
8. Open **Export** and download the Unicode PDF report (`₹` rendered cleanly), formula-safe CSV, and JSON.
9. Navigate to **Compare Loans**, compare `12a_lender_reducing_fee` vs `12b_lender_flat_low_headline`, click **Swap**, and inspect the F16 summary.
10. Open **My Analyses**, rename an entry, verify delete cancellation and confirmation, then click **Demo → Sign out** and confirm transient state clears.
