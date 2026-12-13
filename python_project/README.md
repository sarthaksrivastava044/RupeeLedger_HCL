# Personal Expense Tracker & Budget Dashboard (Banking & Finance)

An industry-grade, GitHub-ready Data Analyst portfolio project built with **Python**, **Pandas**, **SQLite (`sqlite3`)**, **Dash**, and **Plotly** in INR (`₹`).

## Project Structure

```text
.
├── expense_pipeline.py     # Generates 12-month INR raw CSV (~500 rows), cleans edge cases, reconciles totals, loads SQLite
├── dashboard_app.py        # Responsive dark-mode Dash + Plotly web dashboard with live SQLite persistence
├── requirements.txt        # Pinned Python dependencies
├── raw_expenses.csv        # Generated on first pipeline run (includes intentional edge cases)
├── cleaned_expenses.csv    # Generated cleaned dataset
├── data_quality_report.md  # Automated reconciliation & edge-case audit log
└── expenses.db             # Local SQLite database (`expenses` and `monthly_budget` tables)
```

## Quick Start

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Generate data, run Pandas cleaning + reconciliation, and build expenses.db
python expense_pipeline.py

# 4. Launch the interactive dark-mode Dash dashboard (http://127.0.0.1:8050)
python dashboard_app.py
```

## Data Quality & Edge Cases Handled
- **Uncategorised / Blank Categories**: Auto-categorised using deterministic Indian merchant keyword rules.
- **Negative Refund Entries**: Preserved with `is_refund = 1` so Total Spend, Total Refunds, and Net Spend reconcile accurately.
- **Exact Duplicate Transactions**: Identified and removed while reconciling `Raw Net - Duplicate Value == Cleaned Net` (₹0.00 variance).
- **Month-End Boundary Dates**: Verified across all 12 months including `2026-01-31`, `2026-02-28`, and `2026-03-31`.
