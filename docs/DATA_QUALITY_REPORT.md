# Data-Quality & Monthly Reconciliation Report — RupeeLedger (INR ₹)

**Pipeline Source:** `python_project/expense_pipeline.py` & `oracle_sql/04_views_and_queries.sql` (`VW_EDGE_CASE_AUDIT`)  
**Coverage Window:** `2025-12-01` to `2026-11-30` (12 Monthly Cycles · 365 Calendar Days)  
**Audit Status:** **PASS** — Cumulative Reconciliation Variance = **₹0.00**

---

## 1. Executive Data-Quality Scorecard

| Audit Check | Raw Input | Cleaning / Governance Action | Verified Output | Status |
| :--- | ---: | :--- | ---: | :---: |
| **Total Records** | 524 rows | Deduplicate & validate non-zero INR amounts | **510 rows** (`492` debits + `18` refunds) | PASS |
| **Exact Duplicate Postings** | 14 rows (`₹21,166`) | Drop exact duplicates on `(date, LOWER(TRIM(description)), ROUND(amount, 2))` | **14 removed** (`0` duplicates remaining) | PASS |
| **Blank / Uncategorised Expenses** | 48 rows | Deterministic Indian merchant keyword mapping (`CATEGORY_KEYWORD_RULES`); preserve audit flag `WAS_UNCATEGORISED = 'Y'` | **48 auto-categorised** (`0` unmapped) | PASS |
| **Negative Refund Credits** | 18 rows (`-₹23,916`) | Preserve negative algebraic sign (`AMOUNT_INR < 0`), enforce `IS_REFUND = 'Y'` & `TRANSACTION_TYPE = 'REFUND'` via `CHK_FACT_EXP_REFUND_SIGN` + `trg_fact_expenses_bi` | **18 preserved** (`₹23,916` total credits) | PASS |
| **Month-End Boundary Dates** | 12 / 12 months | Date-only canonical parsing (`YYYY-MM-DD`, `DATE` type without timezone shift) + `DIM_DATE.IS_MONTH_END = 'Y'` verification | **12 / 12 month-ends verified** (`19` month-end rows) | PASS |
| **Monthly Total Reconciliation** | 12 months | Assert `Cleaned Net - (Raw Net - Duplicate Value) == 0.00` per month (hard fail if `> ₹0.01`) | **₹0.00 max variance** across all 12 months | PASS |

---

## 2. Edge-Case Handling Details

### A. Missing & Uncategorised Expenses (48 Rows)
- **Root Cause:** UPI P2M and bank exports frequently leave category cells blank (`""`), null, or tagged `"Uncategorised"`.
- **Treatment:** `auto_categorise()` applies ordered case-insensitive keyword rules (e.g., `bescom` / `act fibernet` → *Utilities & Bills*, `hpcl` / `uber` / `fastag` → *Transport & Fuel*, `bigbasket` / `blinkit` / `zepto` → *Groceries*, `society` / `nobroker` → *Housing & Rent*, `amazon` / `flipkart` / `myntra` → *Shopping*).
- **Auditability:** Every inferred row retains `WAS_UNCATEGORISED = 'Y'` (`was_uncategorised = 1` in SQLite) so analysts can inspect rule coverage in `VW_EDGE_CASE_AUDIT`.

### B. Refund Entries & Sign Integrity (18 Rows · ₹23,916)
- **Root Cause:** Cancelled food orders, e-commerce returns, and airline reschedule credits post as negative amounts. Stripping negatives or using `ABS()` overstates spend and creates false budget breaches.
- **Treatment:** Negative amounts remain negative in `FACT_EXPENSES.AMOUNT_INR`. Oracle enforces sign consistency through both check constraint `CHK_FACT_EXP_REFUND_SIGN` and `BEFORE INSERT` trigger `trg_fact_expenses_bi`.
- **Arithmetic Proof:** `Gross Spend (₹10,75,511) − Total Refunds (₹23,916) = Net Spend (₹10,51,595)` with **₹0.00** variance.

### C. Month-End Boundary Dates (28th / 30th / 31st & 23:59 / 00:00 Cutoff Protection)
- **Boundary Coverage:** All 12 calendar month-ends—including 28-day February (`2026-02-28`), 30-day months (`Apr, Jun, Sep, Nov`), and 31-day months (`Dec, Jan, Mar, May, Jul, Aug, Oct`)—contain verified transactions (**19 transactions** across `12/12` month-end dates).
- **23:59 / 00:00 Cutoff Hygiene:**
  - All ingestion pipelines parse dates strictly as calendar dates (`pd.to_datetime(..., format="%Y-%m-%d")` in Python; `DATE 'YYYY-MM-DD'` and `DATE_KEY = YYYYMMDD` in Oracle) rather than UTC-shifted timestamps.
  - Because `YEAR_MONTH` is derived from the local calendar date (`TO_CHAR(TX_DATE, 'YYYY-MM')`) and monthly rollups group by `YEAR_MONTH` instead of open-ended timestamp intervals (`< '2026-03-01 00:00:00'`), a late-night transaction at `23:59:59` on `2026-01-31` stays cleanly in `2026-01` and never bleeds into `2026-02` at `00:00:00`.

---

## 3. Monthly Total Reconciliation vs. Source CSV (`raw_expenses.csv`)

Formula verified per month: `Expected Cleaned Net = Raw Net − Duplicate Value` and `Variance = Cleaned Net − Expected Cleaned Net`.

| Month | Raw Rows | Duplicates Removed | Cleaned Rows | Raw Net (INR) | Duplicate Value (INR) | Cleaned Net (INR) | Variance (INR) | Month-End Verified |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 2025-12 | 43 | 1 | 42 | ₹87,268 | ₹800 | ₹86,468 | ₹0.00 | `2025-12-31` |
| 2026-01 | 44 | 1 | 43 | ₹94,401 | ₹649 | ₹93,752 | ₹0.00 | `2026-01-31` |
| 2026-02 | 43 | 1 | 42 | ₹88,354 | ₹707 | ₹87,647 | ₹0.00 | `2026-02-28` |
| 2026-03 | 44 | 1 | 43 | ₹1,08,128 | ₹450 | ₹1,07,678 | ₹0.00 | `2026-03-31` |
| 2026-04 | 44 | 2 | 42 | ₹94,580 | ₹2,440 | ₹92,140 | ₹0.00 | `2026-04-30` |
| 2026-05 | 43 | 0 | 43 | ₹74,337 | ₹0 | ₹74,337 | ₹0.00 | `2026-05-31` |
| 2026-06 | 44 | 2 | 42 | ₹85,818 | ₹3,810 | ₹82,008 | ₹0.00 | `2026-06-30` |
| 2026-07 | 44 | 1 | 43 | ₹81,536 | ₹2,970 | ₹78,566 | ₹0.00 | `2026-07-31` |
| 2026-08 | 43 | 1 | 42 | ₹84,651 | ₹650 | ₹84,001 | ₹0.00 | `2026-08-31` |
| 2026-09 | 44 | 1 | 43 | ₹87,429 | ₹2,630 | ₹84,799 | ₹0.00 | `2026-09-30` |
| 2026-10 | 43 | 1 | 42 | ₹98,572 | ₹840 | ₹97,732 | ₹0.00 | `2026-10-31` |
| 2026-11 | 45 | 2 | 43 | ₹87,687 | ₹5,220 | ₹82,467 | ₹0.00 | `2026-11-30` |
| **Total** | **524** | **14** | **510** | **₹10,72,761** | **₹21,166** | **₹10,51,595** | **₹0.00** | **12 / 12** |
