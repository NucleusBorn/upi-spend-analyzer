# Personal UPI Spend Analyzer

Combine PhonePe, Google Pay, Paytm and bank statements into one dashboard: categorized spending, trends, recurring payments, forecast and anomaly alerts.

**Pipeline:** statements (CSV/PDF) → Pandas parsing and cleaning → merchant categorization (keyword rules, then Paytm tags) → SQLite analytics → Streamlit + Altair dashboard.

## Run
```bash
pip install -r requirements.txt
streamlit run app.py          # or: python -m streamlit run app.py
pytest
```
Drop statements into the `statements/` folder (auto-loaded) or upload several at once in the sidebar. With no statements the app shows a welcome screen, never fake numbers. Tick "Preview with demo data" in the sidebar to see a generated demo (`python generate_sample.py` regenerates it).

## Features
- Import: CSV, PhonePe PDF, Google Pay PDF, Paytm PDF, Fam (FamX) wallet PDF, Navi PDF, and bank-statement PDFs with tables
- Self-transfers (topping up a wallet from your own bank) are detected and kept out of spending and income
- Multi-file merge with de-duplication (UPI reference numbers where available; repeat payments inside one file are kept)
- Dashboard tabs: Overview (daily spend with 7-day average, category trends, month-vs-month pace, forecast, anomaly alerts), Categories (donut and ranking), Merchants (top merchants, recurring payments), Patterns (weekday averages, spending calendar), Transactions (search and CSV export)
- Smarter categories: keyword rules, then Paytm tags, then a shop-vs-person guess from the UPI ID (shop QR codes vs personal IDs)
- Refunds reduce spending instead of counting as income
- Label merchants once in the app (saved to merchants.csv, see merchants.example.csv); your labels override the built-in rules
- Budgets: monthly limit per category with progress bars and a month-end pace projection (saved to budgets.json)
- Insights include a small-payments check (many tiny UPI payments add up) and a findings download with no merchant or people names, safe to paste into a README
- Bank accounts are read from each statement and recognised across apps (the same SBI account in Google Pay, Paytm and Navi counts as one); pick accounts and a one-click period (1 month, 3, 6, 1 year, all time or custom)
- Guided statement download: pick your bank or app and a period (1 month to 1 year) and get the exact steps, with the dates to enter (steps checked against public help pages, Dec 2026)
- Reads CSV, Excel and PDF, including password-protected PDFs (password typed in the sidebar, never saved), and cleans bank UPI narrations like UPI/DR/<ref>/<name>/...
- Filters: date range, app, category

## On a phone
The page adapts to narrow screens (cards wrap two across, legends move below the charts). On the same Wi-Fi, open the Network URL that Streamlit prints from your phone's browser; if campus Wi-Fi blocks it, use your phone's hotspot.

## Privacy
Everything runs locally. Real statements are excluded from git (`*.pdf`, `statements/*`).

## Findings (fill in from your data)
- Food delivery was __% of spend; weekends were __x weekdays.

## Roadmap
SMS parsing for bank debit alerts, budget goals, fuzzy merchant matching (rapidfuzz).
