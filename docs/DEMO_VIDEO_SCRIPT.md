# RupeeLedger — 90–120 Second Demo Video Script & Screen Walkthrough

**Recorded Demo Video:** [https://drive.google.com/drive/folders/18h9K4NZq2bP-kmEsjtjXF9OExF8NKDo4?usp=sharing](https://drive.google.com/drive/folders/18h9K4NZq2bP-kmEsjtjXF9OExF8NKDo4?usp=sharing)  
**Target Duration:** `1:45` (105 seconds — comfortably inside the 90–120s window)  
**Tone:** Crisp, data-driven, senior Banking & Finance Data Analyst presentation  
**Setup Checklist Before Recording:**
- Terminal open in `python_project/` with virtual environment activated (`pip install -r requirements.txt`)
- Oracle SQL Developer / Live SQL open with `oracle_sql/03_plsql_budget_check.sql` and `05_sample_reconciliation_and_breach_verify.sql` ready
- Browser open to the live RupeeLedger dashboard (`http://localhost:3000`) and `docs/er_star_schema.png` / `docs/INSIGHTS_SUMMARY.md`

---

## Time-Stamped Walkthrough Script

### `[0:00 – 0:15]` Opening Hook & Project Architecture
- **On Screen:** Start on `README.md` showing the title, Star-Schema ER diagram (`docs/er_star_schema.png`), and deliverables tree.
- **Narration:**  
  *"Hi, I'm presenting **RupeeLedger**, an end-to-end Banking & Finance Personal Expense Tracker and Budget Governance platform built in Indian Rupees. Real bank and UPI exports fail standard dashboards because of blank categories, negative refunds, duplicate postings, and midnight month-end timestamps. RupeeLedger solves all four with Python ETL, an Oracle Star Schema with PL/SQL budget checks, and a live interactive dashboard."*

### `[0:15 – 0:38]` Raw Edge-Case CSV & Python Reconciliation Run
- **On Screen:** Briefly scroll `python_project/sample_expenses.csv` highlighting:
  - Missing/dirty categories (`""`, `"   "`, `NULL`, `N/A`, `uncategorized`, `Unknown`)
  - Negative refund rows (`-2400.00`, `-3650.00`, `-1499.00`)
  - Month-end timestamps (`2026-02-28 23:59:59` next to `2026-03-01 00:00:00`)
- **Terminal Command Run Live:**
  ```bash
  python expense_pipeline.py --input sample_expenses.csv
  python reconcile_check.py --raw sample_expenses.csv --cleaned cleaned_expenses.csv
  ```
- **Narration:**  
  *"Here is our multi-month INR sample ledger with deliberate edge cases—blank and `N/A` categories, negative refunds, non-leap February 28th at `23:59:59`, and March 1st at `00:00:00`. Running `expense_pipeline.py` and `reconcile_check.py` parses local timestamps with zero month drift, normalizes all 9 dirty category values into `Uncategorised`, separates `₹11,559` in refunds from gross spend, and passes every assertion with **₹0.00 reconciliation variance** across all four months—immediately flagging January and March as `BREACHED`."*

### `[0:38 – 1:02]` Oracle Star Schema & PL/SQL Budget Breach Engine
- **On Screen:** Show `oracle_sql/01_ddl_schema.sql` (Star Schema tables), then execute `sp_verify_monthly_envelope_breach(NULL);` and **Query A / Query C** from `oracle_sql/05_sample_reconciliation_and_breach_verify.sql` showing `DBMS_OUTPUT` and the breach table.
- **Narration:**  
  *"On the database layer, our Oracle Star Schema separates `FACT_EXPENSES` and `FACT_MONTHLY_BUDGET` from `DIM_DATE`, `DIM_CATEGORY`, and `DIM_MERCHANT`. A non-mutating `BEFORE INSERT` trigger guarantees refund sign consistency, while our PL/SQL procedure `sp_check_monthly_budget` evaluates every category-month against its ceiling and logs `BREACHED`, `NEAR_LIMIT`, or `WITHIN_BUDGET` into `BUDGET_ALERT_LOG`. Across 12 months, all 96 category-months show **0 mismatches** between live views and PL/SQL logs—flagging 32 category breaches and 4 aggregate monthly overruns."*

### `[1:02 – 1:28]` Live Interactive Dashboard & Future Projection
- **On Screen:** Switch to the RupeeLedger web app (`Overview` → `Ledger Audit` → `Budget Alerts`):
  1. Show KPI cards (Gross Spend `₹10,75,511`, Refunds `₹23,916`, Net Spend `₹10,51,595`, `99.6%` Utilization).
  2. Hover the Monthly Trend chart (highlighting the March `₹1,07,678` and October `₹97,732` peaks) and point out the **Future Projection** OLS Linear Regression card (`₹83,172` projected EOM).
  3. Filter `Ledger Audit` by `Refunds Only` and `Auto-Categorised` to show full audit traceability.
- **Narration:**  
  *"In the live dashboard, users monitor Gross vs. Net spend, drill into category utilization, and inspect every refund or auto-categorised row in the Ledger Audit view. Our linear regression Future Projection card estimates end-of-month spend at **₹83,172**—warning users before month-end pantry and travel spikes breach their ₹88,000 ceiling."*

### `[1:28 – 1:45]` Insights Summary & Closing
- **On Screen:** Briefly flash `docs/INSIGHTS_SUMMARY.md` (Recommendations section) and return to `README.md`.
- **Narration:**  
  *"Finally, our Insights Summary translates these findings into action—like reallocating ₹800/month from the Housing surplus into Groceries and Transport to eliminate recurring breach alerts without raising total spend. All Python scripts, Oracle SQL/PL-SQL files, reconciliation reports, and documentation are reproducible right from the repository. Thank you for watching!"*
