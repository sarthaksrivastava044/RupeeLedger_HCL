# RupeeLedger — Personal Expense Tracker & Budget Dashboard

**Project Alignment:** Row 9 — *Personal Expense Tracker and Budget Dashboard*  
**Domain:** Banking & Finance (Retail Personal Cash-Flow & Budget Governance)  
**Reporting Currency:** Indian Rupee (`INR ₹`, Indian numbering format `₹10,51,595`)  
**Dataset Horizon:** 12 Monthly Cycles (`2025-12-01` through `2026-11-30`, 365 calendar days)

---

## 1. Problem Statement & Business Context

Urban Indian retail banking customers transact across fragmented payment rails—UPI apps, credit/debit cards, standing instructions, and instant commerce platforms (Swiggy, Zomato, BigBasket, Blinkit, Zepto, Amazon, Flipkart, IndiGo). Raw bank and card exports routinely contain four structural data-quality hazards that distort personal budgeting:

1. **Blank or Uncategorised Merchant Entries:** Missing category tags caused by inconsistent MCC (Merchant Category Code) mapping on UPI P2M transfers.
2. **Refund & Reversal Credits:** Returned e-commerce orders, cancelled food deliveries, and airline reschedule credits appear as negative amounts; stripping or taking `ABS()` inflates spend and hides net cash outflow.
3. **Duplicate Postings:** Double-posted UPI or card settlement rows inflate monthly totals if not deduplicated and reconciled against the raw ledger.
4. **Month-End Boundary Truncation:** Transactions posted on the final calendar day (`31 Dec`, `31 Jan`, `28 Feb`, `31 Mar`, etc.) are frequently dropped by naive date-range filters (`< '2026-03-01'` vs. string comparisons or malformed timestamps).

**RupeeLedger** solves this end-to-end across four synchronized analytics layers:
- **Python ETL & Dash/SQLite Suite** (`python_project/`)
- **Oracle SQL Star Schema & PL/SQL Governance Engine** (`oracle_sql/`)
- **Power BI Executive Dashboard Blueprint** (`powerbi/POWERBI_DASHBOARD_SPEC.md`)
- **Full-Stack Live Web Application** (React + TypeScript + Express + PostgreSQL/Drizzle + Firebase Auth + Linear Regression EOM Projection)

---

## 2. Formal KPI Definitions

All KPI formulas are mathematically identical across the TypeScript analytics engine (`src/utils/analytics.ts`), Python ETL (`python_project/expense_pipeline.py`), Oracle SQL views (`oracle_sql/04_views_and_queries.sql`), and Power BI DAX measures (`powerbi/POWERBI_DASHBOARD_SPEC.md`):

| KPI | Formal Formula | Sign & Treatment Rules | Verified 12-Month Value |
| :--- | :--- | :--- | ---: |
| **Gross Spend** | $\sum_{a_i > 0} a_i$ | Sum of all positive debit transactions (`AMOUNT_INR > 0`, 492 debit entries) | **₹10,75,511** |
| **Total Refunds** | $\sum_{a_i < 0} |a_i|$ | Absolute value of all negative credit adjustments (`AMOUNT_INR < 0`, 18 refund entries) | **₹23,916** |
| **Net Spend** | $\sum a_i = \text{Gross Spend} - \text{Total Refunds}$ | True cash outflow after merchant returns and fare reversals (510 cleaned entries) | **₹10,51,595** |
| **Monthly Budget Limit** | $\sum_{c \in C} L_c \times M$ | Monthly ceiling (`₹88,000/month`) scaled by active months $M$ ($M = 12 \Rightarrow \text{₹10,56,000}$) | **₹10,56,000** |
| **Budget Variance** | $\text{Net Spend} - \text{Budget Limit}$ | Positive (`+₹`) indicates overrun / breach; negative (`-₹`) indicates savings buffer | **-₹4,405** |
| **Budget Utilization %** | $\frac{\text{Net Spend}}{\text{Budget Limit}} \times 100$ | Status bands: `<80%` (`WITHIN_BUDGET`), `80%–100%` (`NEAR_LIMIT`), `>100%` (`BREACHED`) | **99.6%** |
| **Reconciliation Variance** | $\text{Cleaned Net} - (\text{Raw Net} - \text{Duplicate Net})$ | Must equal `₹0.00` for every calendar month; pipeline raises an error if $> ₹0.01$ | **₹0.00** |

### Monthly Budget Ceilings by Category (Default Allocation)

| Category | Budget Group | Essential | Monthly Ceiling (INR) | 12-Month Allocation (INR) |
| :--- | :--- | :---: | ---: | ---: |
| Housing & Rent | Needs | Yes | ₹28,000 | ₹3,36,000 |
| Groceries | Needs | Yes | ₹16,500 | ₹1,98,000 |
| Shopping | Wants | No | ₹12,000 | ₹1,44,000 |
| Entertainment & Travel | Wants | No | ₹9,500 | ₹1,14,000 |
| Transport & Fuel | Needs | Yes | ₹7,200 | ₹86,400 |
| Dining & Food | Wants | No | ₹6,500 | ₹78,000 |
| Utilities & Bills | Needs | Yes | ₹4,500 | ₹54,000 |
| Healthcare | Essential-Health | Yes | ₹3,800 | ₹45,600 |
| **Total** | — | — | **₹88,000** | **₹10,56,000** |

---

## 3. Star-Schema & Entity-Relationship Architecture

The Oracle analytical warehouse (`oracle_sql/01_ddl_schema.sql`) uses a clean **Star Schema** centered on two fact tables (`FACT_EXPENSES` and `FACT_MONTHLY_BUDGET`), three conformed dimensions (`DIM_DATE`, `DIM_CATEGORY`, `DIM_MERCHANT`), and a PL/SQL governance audit table (`BUDGET_ALERT_LOG`).

![RupeeLedger Star Schema ER Diagram](er_star_schema.png)

```mermaid
erDiagram
    DIM_DATE {
        NUMBER(8) DATE_KEY PK "YYYYMMDD"
        DATE CALENDAR_DATE UK
        NUMBER(4) YEAR_NUM
        NUMBER(2) MONTH_NUM
        NUMBER(2) DAY_OF_MONTH
        VARCHAR(7) YEAR_MONTH "YYYY-MM"
        VARCHAR(10) MONTH_SHORT_LABEL "e.g. Jan 26"
        VARCHAR(7) QUARTER_LABEL "e.g. 2026-Q1"
        VARCHAR(12) DAY_NAME
        CHAR(1) IS_WEEKEND "Y/N"
        CHAR(1) IS_MONTH_END "Y/N (28/30/31st)"
    }

    DIM_CATEGORY {
        NUMBER(4) CATEGORY_ID PK
        VARCHAR(60) CATEGORY_NAME UK
        VARCHAR(20) BUDGET_GROUP "Needs | Wants | Essential-Health"
        CHAR(1) IS_ESSENTIAL "Y/N"
        NUMBER(12_2) DEFAULT_MONTHLY_INR
        VARCHAR(250) KEYWORD_RULE_SUMMARY
    }

    DIM_MERCHANT {
        NUMBER(6) MERCHANT_ID PK
        VARCHAR(160) MERCHANT_NAME UK
        NUMBER(4) DEFAULT_CATEGORY_ID FK
        VARCHAR(30) MERCHANT_CHANNEL "UPI | UPI/CARD | REFUND_CREDIT"
    }

    FACT_EXPENSES {
        NUMBER EXPENSE_ID PK "IDENTITY"
        NUMBER(8) DATE_KEY FK
        DATE TX_DATE
        VARCHAR(7) YEAR_MONTH "YYYY-MM"
        NUMBER(4) CATEGORY_ID FK
        NUMBER(6) MERCHANT_ID FK
        VARCHAR(160) DESCRIPTION
        NUMBER(12_2) AMOUNT_INR "Debit > 0, Refund < 0"
        VARCHAR(10) TRANSACTION_TYPE "EXPENSE | REFUND"
        CHAR(1) IS_REFUND "Y/N"
        CHAR(1) WAS_UNCATEGORISED "Y/N"
        VARCHAR(20) SOURCE_CHANNEL
        TIMESTAMP CREATED_AT
    }

    FACT_MONTHLY_BUDGET {
        NUMBER BUDGET_ID PK "IDENTITY"
        VARCHAR(7) YEAR_MONTH UK "YYYY-MM"
        NUMBER(4) CATEGORY_ID FK,UK
        NUMBER(12_2) MONTHLY_LIMIT_INR
        NUMBER(5_2) WARNING_PCT "Default 80.00"
        TIMESTAMP UPDATED_AT
    }

    BUDGET_ALERT_LOG {
        NUMBER ALERT_ID PK "IDENTITY"
        VARCHAR(7) YEAR_MONTH
        NUMBER(4) CATEGORY_ID FK
        NUMBER(12_2) GROSS_SPEND_INR
        NUMBER(12_2) REFUNDS_INR
        NUMBER(12_2) NET_SPEND_INR
        NUMBER(12_2) MONTHLY_LIMIT_INR
        NUMBER(12_2) VARIANCE_INR "Net - Limit"
        NUMBER(7_2) UTILIZATION_PCT
        VARCHAR(20) ALERT_STATUS "BREACHED | NEAR_LIMIT | WITHIN_BUDGET"
        VARCHAR(250) ALERT_MESSAGE
        TIMESTAMP CHECKED_AT
    }

    DIM_DATE ||--o{ FACT_EXPENSES : "date_key (1:N)"
    DIM_CATEGORY ||--o{ FACT_EXPENSES : "category_id (1:N)"
    DIM_MERCHANT ||--o{ FACT_EXPENSES : "merchant_id (1:N)"
    DIM_CATEGORY ||--o{ DIM_MERCHANT : "default_category_id (1:N)"
    DIM_CATEGORY ||--o{ FACT_MONTHLY_BUDGET : "category_id (1:N)"
    DIM_CATEGORY ||--o{ BUDGET_ALERT_LOG : "category_id (1:N)"
```

> Standalone Mermaid source: [`docs/er_star_schema.mmd`](er_star_schema.mmd) · Rendered image: [`docs/er_star_schema.png`](er_star_schema.png)

### Table Grain & Key Relationships

| Table | Role | Grain | Row Count | Primary / Unique Keys |
| :--- | :--- | :--- | ---: | :--- |
| `DIM_DATE` | Conformed Dimension | 1 row per calendar day (`2025-12-01` to `2026-11-30`) | 365 | `PK (DATE_KEY)`, `UQ (CALENDAR_DATE)` |
| `DIM_CATEGORY` | Conformed Dimension | 1 row per standardized banking category | 8 | `PK (CATEGORY_ID)`, `UQ (CATEGORY_NAME)` |
| `DIM_MERCHANT` | Conformed Dimension | 1 row per distinct Indian merchant / refund narrative | 39 | `PK (MERCHANT_ID)`, `UQ (MERCHANT_NAME)` |
| `FACT_MONTHLY_BUDGET` | Plan Fact | 1 row per `(YEAR_MONTH, CATEGORY_ID)` | 96 | `PK (BUDGET_ID)`, `UQ (YEAR_MONTH, CATEGORY_ID)` |
| `FACT_EXPENSES` | Transaction Fact | 1 row per cleaned INR debit or refund | 510 | `PK (EXPENSE_ID)`, FKs to Date, Category, Merchant |
| `BUDGET_ALERT_LOG` | PL/SQL Audit Table | 1 row per evaluated `(YEAR_MONTH, CATEGORY_ID)` | 96 | `PK (ALERT_ID)`, FK to `DIM_CATEGORY` |

### Database Integrity & Governance Controls
- **Sign-Consistency Check Constraint (`CHK_FACT_EXP_REFUND_SIGN`):** Guarantees that every `AMOUNT_INR < 0` row has `IS_REFUND = 'Y'` and `TRANSACTION_TYPE = 'REFUND'`, while every `AMOUNT_INR > 0` row has `IS_REFUND = 'N'` and `TRANSACTION_TYPE = 'EXPENSE'`.
- **Non-Mutating `BEFORE INSERT` Trigger (`trg_fact_expenses_bi`):** Validates non-zero amounts and valid dates, auto-derives `DATE_KEY` and `YEAR_MONTH`, and synchronizes refund flags on every new insert without triggering Oracle `ORA-04091`.
- **Stored Procedure (`sp_check_monthly_budget`):** Evaluates monthly net spend via `fn_get_category_net_spend` against `FACT_MONTHLY_BUDGET` and logs `BREACHED`, `NEAR_LIMIT`, or `WITHIN_BUDGET` rows into `BUDGET_ALERT_LOG`.

---

## 4. Edge-Case Handling & Reconciliation Summary

Every pipeline run processes the deterministic 12-month raw ledger (`524` raw rows) and validates all four edge-case classes before loading downstream databases:

| Edge-Case Category | Detection & Cleaning Rule | Exact Verified Result |
| :--- | :--- | :--- |
| **Exact Duplicate Rows** | Deduplicate on composite key `(tx_date, LOWER(TRIM(description)), ROUND(amount, 2))`, retaining first occurrence | **14 exact duplicates removed** (Value removed: **₹21,166**), yielding **510 cleaned rows** |
| **Blank / Uncategorised Categories** | Detect empty strings, `'Uncategorised'`, or unrecognized labels; apply deterministic Indian merchant keyword rules (e.g., `bescom` → Utilities, `hpcl` → Transport, `myntra`/`flipkart` → Shopping, `society` → Housing) | **48 rows auto-categorised** (`WAS_UNCATEGORISED = 'Y'`), zero rows left unmapped |
| **Negative Refund Entries** | Preserve negative algebraic sign (`AMOUNT_INR < 0`), set `IS_REFUND = 'Y'` and `TRANSACTION_TYPE = 'REFUND'` so Gross, Refunds, and Net stay auditable | **18 refund entries preserved** totaling **₹23,916** in credits across Shopping, Travel, Dining, Transport, and Groceries |
| **Month-End Boundary Dates (28/30/31st & Midnight Cutoff)** | Canonical calendar-date keys (`YYYY-MM-DD`, `DATE_KEY = YYYYMMDD`, `LAST_DAY(cal_date)`) eliminate UTC `23:59`/`00:00` month drift, including non-leap February (`2026-02-28`) | **12 of 12 month-end boundary dates verified** (`2025-12-31` through `2026-11-30`), covering **19 month-end transactions** |
| **Monthly Reconciliation** | Assert `Cleaned Net - (Raw Net - Duplicate Net) == 0.00` for every month (full breakdown in [`docs/DATA_QUALITY_REPORT.md`](DATA_QUALITY_REPORT.md)) | **₹0.00 variance** across all 12 months (**PASS**) |

### Monthly Reconciliation Audit Table (Raw vs. Cleaned)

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

---

## 5. Insights Summary (12-Month Dataset Findings)

### A. Annual Spend Concentration & Category Utilization

| Category | Gross Spend | Refunds | Net Spend | Annual Budget | Variance | Utilization % | Net Share % | Months Breached |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Housing & Rent | ₹3,26,400 | ₹0 | ₹3,26,400 | ₹3,36,000 | -₹9,600 | 97.1% | 31.0% | 0 |
| Groceries | ₹2,02,234 | ₹640 | ₹2,01,594 | ₹1,98,000 | +₹3,594 | 101.8% | 19.2% | 7 |
| Shopping | ₹1,57,990 | ₹6,796 | ₹1,51,194 | ₹1,44,000 | +₹7,194 | 105.0% | 14.4% | 5 |
| Entertainment & Travel | ₹1,32,508 | ₹13,800 | ₹1,18,708 | ₹1,14,000 | +₹4,708 | 104.1% | 11.3% | 5 |
| Transport & Fuel | ₹90,405 | ₹840 | ₹89,565 | ₹86,400 | +₹3,165 | 103.7% | 8.5% | 6 |
| Dining & Food | ₹75,810 | ₹1,840 | ₹73,970 | ₹78,000 | -₹4,030 | 94.8% | 7.0% | 5 |
| Utilities & Bills | ₹49,654 | ₹0 | ₹49,654 | ₹54,000 | -₹4,346 | 92.0% | 4.7% | 2 |
| Healthcare | ₹40,510 | ₹0 | ₹40,510 | ₹45,600 | -₹5,090 | 88.8% | 3.9% | 2 |
| **Total** | **₹10,75,511** | **₹23,916** | **₹10,51,595** | **₹10,56,000** | **-₹4,405** | **99.6%** | **100.0%** | **32** |

### B. Key Analytical Takeaways
1. **Tight Overall Envelope Masked by Category Breaches:** Although total annual net spend (`₹10,51,595`) finished `₹4,405` below the `₹10,56,000` annual ceiling (`99.6%` utilization), **32 of 96 category-months breached their monthly limits** (`32 BREACHED`, `36 NEAR_LIMIT`, `28 WITHIN_BUDGET`), and **4 aggregate months exceeded the ₹88,000 total monthly cap**: `2026-03` (`₹1,07,678`), `2026-10` (`₹97,732`), `2026-01` (`₹93,752`), and `2026-04` (`₹92,140`).
2. **Seasonal Peaks Drive the Largest Overruns:** The two single largest category-month overruns occurred during fiscal year-end travel (`2026-03` Entertainment & Travel: `₹27,899` vs. `₹9,500` limit, `+₹18,399` overrun) and Diwali festive shopping (`2026-10` Shopping: `₹30,080` vs. `₹12,000` limit, `+₹18,080` overrun).
3. **Chronic Frequency Breaches in Daily Necessities:** **Groceries** breached its `₹16,500` monthly ceiling in **7 of 12 months** (annual overrun `+₹3,594`), and **Transport & Fuel** breached in **6 of 12 months** (annual overrun `+₹3,165`). Re-allocating `₹800/month` from the consistently under-budget Housing & Rent buffer (`-₹9,600/yr`) into Groceries and Transport eliminates routine monthly warning noise without raising total household spend.
4. **Refund Recovery Materially Reduces Discretionary Spend:** Refunds recovered **₹23,916** (`2.22%` of gross outflow), led by **Entertainment & Travel** (`₹13,800` across airline reschedule credits) and **Shopping** (`₹6,796` across Amazon/Myntra returns). Without preserving negative refund signs, Shopping utilization would appear as `109.7%` instead of `105.0%` and Travel as `116.2%` instead of `104.1%`.
5. **Linear Regression Spend Trajectory:** Ordinary Least Squares (OLS) regression across the 12 monthly net spend totals yields a gentle downward slope of **`-₹628/month`** (`R² = 0.06`, reflecting high seasonal variance around March and October), projecting next end-of-month spend at **`₹83,172`** (`94.5%` of the `₹88,000` monthly ceiling, `NEAR_LIMIT`).

---

## 6. Standalone Sample CSV Reconciliation & Verification Suite

In addition to the 12-month warehouse dataset (`510` rows), RupeeLedger includes a self-contained **4-month edge-case validation dataset** (`python_project/sample_expenses.csv`, `81` rows) verified by `python_project/reconcile_check.py` and `oracle_sql/05_sample_reconciliation_and_breach_verify.sql`:

| Month | Rows | Gross Spend (INR) | Refunds (INR / Cnt) | Net Spend (INR) | Uncategorised (Cnt / Net INR) | Month-End / Boundary Rows | Monthly Budget (INR) | Variance (INR) | Util % | Budget Status | Recon Variance |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: | ---: |
| `2026-01` | 20 | ₹98,715.00 | ₹2,920.00 (2) | ₹95,795.00 | 2 / ₹4,400.00 | 2 / 2 | ₹88,000.00 | +₹7,795.00 | 108.9% | **BREACHED** | ₹0.00 |
| `2026-02` | 20 | ₹71,374.00 | ₹1,760.00 (2) | ₹69,614.00 | 2 / ₹3,500.00 | 2 / 3 | ₹88,000.00 | -₹18,386.00 | 79.1% | **WITHIN_BUDGET** | ₹0.00 |
| `2026-03` | 21 | ₹1,11,944.00 | ₹5,149.00 (2) | ₹1,06,795.00 | 3 / ₹4,251.00 | 2 / 3 | ₹88,000.00 | +₹18,795.00 | 121.4% | **BREACHED** | ₹0.00 |
| `2026-04` | 20 | ₹81,494.00 | ₹1,730.00 (2) | ₹79,764.00 | 2 / ₹3,270.00 | 2 / 3 | ₹88,000.00 | -₹8,236.00 | 90.6% | **NEAR_LIMIT** | ₹0.00 |
| **Total** | **81** | **₹3,63,527.00** | **₹11,559.00 (8)** | **₹3,51,968.00** | **9 / ₹15,421.00** | **8 / 11** | **₹3,52,000.00** | **-₹32.00** | **100.0%** | — | **₹0.00** |

### Companion Portfolio Documents
- **Insights & Actionable Recommendations:** [`docs/INSIGHTS_SUMMARY.md`](INSIGHTS_SUMMARY.md)
- **Data Quality & 12-Month Source Reconciliation:** [`docs/DATA_QUALITY_REPORT.md`](DATA_QUALITY_REPORT.md)
- **Recorded Demo Video Walkthrough:** [https://drive.google.com/drive/folders/18h9K4NZq2bP-kmEsjtjXF9OExF8NKDo4?usp=sharing](https://drive.google.com/drive/folders/18h9K4NZq2bP-kmEsjtjXF9OExF8NKDo4?usp=sharing)
- **90–120s Demo Video Script & Walkthrough:** [`docs/DEMO_VIDEO_SCRIPT.md`](DEMO_VIDEO_SCRIPT.md)
- **Oracle Verification & Parity Script:** [`oracle_sql/05_sample_reconciliation_and_breach_verify.sql`](../oracle_sql/05_sample_reconciliation_and_breach_verify.sql)
