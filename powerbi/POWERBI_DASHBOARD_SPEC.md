# Power BI Executive Dashboard Specification — RupeeLedger (INR ₹)

**Target Deliverable:** `RupeeLedger_Budget_Dashboard.pbix` (Power BI Desktop)  
**Domain:** Banking & Finance — Personal Expense Tracker & Budget Dashboard  
**Data Sources Supported:**
1. **Oracle Database** (`oracle_sql/01_ddl_schema.sql` + `02_load_data.sql` + `04_views_and_queries.sql` — recommended Star Schema connection)
2. **CSV / SQLite Export** (`python_project/cleaned_expenses.csv` + `expenses.db` via ODBC or Python script connector)

---

## 1. Data Model & Relationships (Star Schema)

Import the five core tables (or import `cleaned_expenses.csv` and derive `DIM_DATE`, `DIM_CATEGORY`, and `FACT_MONTHLY_BUDGET` in Power Query):

| Table | Role | Key Columns |
| :--- | :--- | :--- |
| `DIM_DATE` | Mark as **Date Table** (`CALENDAR_DATE`) | `DATE_KEY`, `CALENDAR_DATE`, `YEAR_MONTH` (sort by `YEAR_NUM * 100 + MONTH_NUM`), `MONTH_SHORT_LABEL`, `QUARTER_LABEL`, `IS_MONTH_END` |
| `DIM_CATEGORY` | Dimension | `CATEGORY_ID`, `CATEGORY_NAME`, `BUDGET_GROUP`, `IS_ESSENTIAL`, `DEFAULT_MONTHLY_INR` |
| `DIM_MERCHANT` | Dimension | `MERCHANT_ID`, `MERCHANT_NAME`, `MERCHANT_CHANNEL` |
| `FACT_EXPENSES` | Fact (510 rows) | `EXPENSE_ID`, `DATE_KEY`, `TX_DATE`, `YEAR_MONTH`, `CATEGORY_ID`, `MERCHANT_ID`, `AMOUNT_INR`, `TRANSACTION_TYPE`, `IS_REFUND`, `WAS_UNCATEGORISED` |
| `FACT_MONTHLY_BUDGET` | Fact (96 rows) | `BUDGET_ID`, `YEAR_MONTH`, `CATEGORY_ID`, `MONTHLY_LIMIT_INR`, `WARNING_PCT` |

### Required Model Relationships
Create these **Single-direction (`1 → *`)** relationships in **Model View**:
1. `DIM_DATE[DATE_KEY]` (`1`) $\rightarrow$ `FACT_EXPENSES[DATE_KEY]` (`*`)
2. `DIM_CATEGORY[CATEGORY_ID]` (`1`) $\rightarrow$ `FACT_EXPENSES[CATEGORY_ID]` (`*`)
3. `DIM_MERCHANT[MERCHANT_ID]` (`1`) $\rightarrow$ `FACT_EXPENSES[MERCHANT_ID]` (`*`)
4. `DIM_CATEGORY[CATEGORY_ID]` (`1`) $\rightarrow$ `FACT_MONTHLY_BUDGET[CATEGORY_ID]` (`*`)
5. *(For `YEAR_MONTH` filtering across both facts)* Create a lightweight bridge table **`DIM_YEAR_MONTH`** (`DISTINCT(DIM_DATE[YEAR_MONTH])` with `YEAR_MONTH_SORT`) linked `1 → *` to `DIM_DATE[YEAR_MONTH]` and `1 → *` to `FACT_MONTHLY_BUDGET[YEAR_MONTH]`.

> **Sorting Tip:** In **Data View**, select `DIM_DATE[MONTH_SHORT_LABEL]` and set **Sort by column** to `YEAR_MONTH` (or `YEAR_NUM * 100 + MONTH_NUM`) so charts order chronologically from `Dec 25` to `Nov 26` instead of alphabetically.

---

## 2. Exact DAX Measures (`_Measures` Table)

Create a dedicated measure table named `_Measures` (`Home → Enter Data → _Measures`) and paste the following exact DAX formulas. Format INR currency measures using custom format string `"₹"#,##0;-"₹"#,##0;"₹"0` (or `en-IN` locale currency).

### Core Financial KPIs

```dax
Gross Spend (INR) =
CALCULATE(
    SUM(FACT_EXPENSES[AMOUNT_INR]),
    FACT_EXPENSES[AMOUNT_INR] > 0
)
```

```dax
Total Refunds (INR) =
VAR RawRefunds =
    CALCULATE(
        SUM(FACT_EXPENSES[AMOUNT_INR]),
        FACT_EXPENSES[AMOUNT_INR] < 0
    )
RETURN
    ABS(COALESCE(RawRefunds, 0))
```

```dax
Net Spend (INR) =
COALESCE(SUM(FACT_EXPENSES[AMOUNT_INR]), 0)
```

```dax
Monthly Budget Limit (INR) =
COALESCE(SUM(FACT_MONTHLY_BUDGET[MONTHLY_LIMIT_INR]), 0)
```

```dax
Budget Variance (INR) =
[Net Spend (INR)] - [Monthly Budget Limit (INR)]
```

```dax
Budget Utilization % =
DIVIDE([Net Spend (INR)], [Monthly Budget Limit (INR)], 0)
```

```dax
Category Spend Share % =
DIVIDE(
    MAX(0, [Net Spend (INR)]),
    CALCULATE(
        [Net Spend (INR)],
        ALLSELECTED(DIM_CATEGORY[CATEGORY_NAME])
    ),
    0
)
```

### Breach Governance, Threshold Alerts & Data-Quality Audit Measures

```dax
Budget Status =
VAR Util = [Budget Utilization %]
RETURN
    SWITCH(
        TRUE(),
        [Monthly Budget Limit (INR)] = 0, "NO_BUDGET",
        Util > 1, "BREACHED",
        Util >= 0.80, "NEAR_LIMIT",
        "WITHIN_BUDGET"
    )
```

```dax
Budget Breach Count =
COUNTROWS(
    FILTER(
        SUMMARIZE(
            FACT_MONTHLY_BUDGET,
            FACT_MONTHLY_BUDGET[YEAR_MONTH],
            DIM_CATEGORY[CATEGORY_NAME]
        ),
        [Net Spend (INR)] > [Monthly Budget Limit (INR)]
            && [Monthly Budget Limit (INR)] > 0
    )
)
```

```dax
Categories >= 80% Limit =
COUNTROWS(
    FILTER(
        VALUES(DIM_CATEGORY[CATEGORY_NAME]),
        [Budget Utilization %] >= 0.80
    )
)
```

```dax
Transaction Count =
COUNTROWS(FACT_EXPENSES)
```

```dax
Refund Count =
CALCULATE(
    COUNTROWS(FACT_EXPENSES),
    FACT_EXPENSES[IS_REFUND] = "Y"
)
```

```dax
Auto-Categorised Count =
CALCULATE(
    COUNTROWS(FACT_EXPENSES),
    FACT_EXPENSES[WAS_UNCATEGORISED] = "Y"
)
```

```dax
Month-End Boundary Tx Count =
CALCULATE(
    COUNTROWS(FACT_EXPENSES),
    DIM_DATE[IS_MONTH_END] = "Y"
)
```

```dax
Reconciliation Variance (INR) =
[Net Spend (INR)] - ([Gross Spend (INR)] - [Total Refunds (INR)])
```

```dax
Status Color Hex =
SWITCH(
    [Budget Status],
    "BREACHED", "#EF4444",
    "NEAR_LIMIT", "#F59E0B",
    "#10B981"
)
```

### Verification Benchmarks (All 12 Months Unfiltered)
When all slicers are cleared, verify these exact KPI totals in Power BI Desktop before saving `.pbix`:
- **Gross Spend (INR):** `₹10,75,511`
- **Total Refunds (INR):** `₹23,916` (`18` refund entries)
- **Net Spend (INR):** `₹10,51,595` (`510` transactions)
- **Monthly Budget Limit (INR):** `₹10,56,000` (`₹88,000 × 12`)
- **Budget Variance (INR):** `-₹4,405`
- **Budget Utilization %:** `99.6%`
- **Budget Breach Count:** `32`
- **Reconciliation Variance (INR):** `₹0`

---

## 3. Canvas Layout, Slicers & Visual Specifications

Configure canvas settings to **16:9 (`1280 × 720` or `1440 × 810`)**, Dark Canvas background **`#0B1120`**, Card surface **`#111827`**, 1px subtle border **`#1E293B`**, and `Segoe UI` / `DIN` tabular figures.

### Top Slicer Bar (Synced Across Pages)
Add three horizontal slicers at the top of **Page 1 (Executive Overview)**:
1. **`Year-Month` Slicer:** Field `DIM_YEAR_MONTH[YEAR_MONTH]` (Dropdown with "Select All", chronological `2025-12` to `2026-11`).
2. **`Category` Slicer:** Field `DIM_CATEGORY[CATEGORY_NAME]` (Dropdown with Multi-Select for the 8 banking categories).
3. **`Transaction Type` Slicer:** Field `FACT_EXPENSES[TRANSACTION_TYPE]` (Tile/Horizontal slicer: `EXPENSE`, `REFUND`).

### Row 1 — 4 Executive KPI Cards (New Card Visual)
1. **Total Spend (Gross):** `[Gross Spend (INR)]` + reference label `[Transaction Count] - [Refund Count]` debit entries.
2. **Net Spend (After Refunds):** `[Net Spend (INR)]` + reference label `[Budget Utilization %]` of `[Monthly Budget Limit (INR)]`.
3. **Total Refunds:** `[Total Refunds (INR)]` (Emerald `#10B981`) + reference label `[Refund Count]` credits.
4. **Budget Breach Count:** `[Budget Breach Count]` (Conditional Red `#EF4444` when `> 0`) + reference label `[Categories >= 80% Limit]` categories at `>=80%`.

### Row 2 — Core Charts (2-Column Split: 60% Left / 40% Right)
1. **Monthly Spend Trend Line Chart (Left):**
   - **Visual:** Line Chart
   - **X-axis:** `DIM_DATE[MONTH_SHORT_LABEL]` (sorted chronologically by `YEAR_MONTH`)
   - **Y-axis:** `[Net Spend (INR)]` (Solid Sky `#38BDF8`), `[Gross Spend (INR)]` (Subtle Slate `#94A3B8`), `[Monthly Budget Limit (INR)]` (Dashed Emerald `#10B981`)
   - **Analytics Pane:** Enable **Trend Line** (linear OLS overlay matching the web app's Future Projection card) and **Constant Line** if viewing a single category.
2. **Category Breakdown Donut / Pie Chart (Right):**
   - **Visual:** Donut Chart (inner radius `62%`)
   - **Legend:** `DIM_CATEGORY[CATEGORY_NAME]`
   - **Values:** `[Net Spend (INR)]`
   - **Tooltips:** Add `[Category Spend Share %]`, `[Budget Utilization %]`, and `[Budget Status]`.

### Row 3 — Budget Breach Drill-Down Matrix & Bar Comparison
1. **Budget vs. Actual Clustered Column Chart (Left 45%):**
   - **X-axis:** `DIM_CATEGORY[CATEGORY_NAME]`
   - **Y-axis:** `[Monthly Budget Limit (INR)]` (`#334155`) and `[Net Spend (INR)]` (Conditional bar fill using Field Value `[Status Color Hex]`).
2. **Budget Breach Drill-Down Matrix (Right 55%):**
   - **Visual:** Matrix
   - **Rows (Hierarchy for Drill-Down):**
     1. `DIM_CATEGORY[CATEGORY_NAME]`
     2. `DIM_YEAR_MONTH[YEAR_MONTH]`
     3. `DIM_MERCHANT[MERCHANT_NAME]`
   - **Values:** `[Net Spend (INR)]`, `[Monthly Budget Limit (INR)]`, `[Budget Variance (INR)]`, `[Budget Utilization %]`, `[Budget Status]`
   - **Conditional Formatting:**
     - Apply **Background Color / Font Color** rules on `[Budget Utilization %]`: `> 1.00` = `#EF4444` (Breached), `0.80–1.00` = `#F59E0B` (Near Limit), `< 0.80` = `#10B981` (Within Budget).
     - Enable **Stepped Layout** + **`+/-` Row Icons** so reviewers can click any breached category (e.g., `Shopping`, `Entertainment & Travel`, `Groceries`) to drill down directly to the breached month (`2026-10`, `2026-03`, `2026-01`) and underlying merchant transactions.
   - **Visual-Level Filter (Optional Toggle / Bookmark):** Create two bookmarks — **All Categories** and **Breaches Only (`[Budget Status] = "BREACHED"`)** — for instant executive auditing.

### Page 2 — Data Quality & Edge-Case Audit Page (Optional Second Tab)
- KPI Cards: `[Auto-Categorised Count]` (`48`), `[Refund Count]` (`18`), `[Month-End Boundary Tx Count]` (`19`), `[Reconciliation Variance (INR)]` (`₹0`).
- Table Visual listing all month-end boundary transactions (`DIM_DATE[IS_MONTH_END] = "Y"`) verifying `2025-12-31` through `2026-11-30`.

---

## 4. Step-by-Step Build & Save Checklist (`.pbix`)

1. Open **Power BI Desktop** and load data via either **Get Data → Oracle Database** (after executing `oracle_sql/01`–`04`) or **Get Data → Text/CSV** (`python_project/cleaned_expenses.csv` after running `python expense_pipeline.py`).
2. Verify column data types in **Power Query Editor**: `TX_DATE` = Date, `AMOUNT_INR` / `MONTHLY_LIMIT_INR` = Fixed Decimal Number, `IS_REFUND` / `WAS_UNCATEGORISED` = Text.
3. Build the Star Schema relationships in **Model View** and mark `DIM_DATE` as the official Date Table.
4. Create `_Measures` and paste all DAX formulas from Section 2; confirm the 8 verification benchmarks match exactly.
5. Assemble Page 1 (Slicers, 4 KPI Cards, Monthly Trend Line, Category Donut, Budget vs. Actual Bar, Breach Drill-Down Matrix) and Page 2 (ETL Audit).
6. Save as `powerbi/RupeeLedger_Budget_Dashboard.pbix` and commit alongside this specification.
