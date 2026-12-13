-- ============================================================================
-- Project: RupeeLedger — Personal Expense Tracker & Budget Dashboard
-- Domain : Banking & Finance (Currency: INR ₹)
-- File   : oracle_sql/04_views_and_queries.sql
-- Purpose: Analytical Reporting Views + Reconciliation, Breach Audit &
--          Month-End Boundary Verification Queries
-- Target : Oracle Database 19c / 21c / 23ai / Oracle XE / Oracle Live SQL
-- ============================================================================

-- ----------------------------------------------------------------------------
-- VIEW 1: VW_MONTHLY_BUDGET_PERFORMANCE
-- Grain : 1 row per (YEAR_MONTH, CATEGORY_ID) — 96 rows across 12 months
-- Used for budget vs. actual dashboards, Power BI import, and breach reporting.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_monthly_budget_performance AS
SELECT
  b.year_month,
  c.category_id,
  c.category_name,
  c.budget_group,
  c.is_essential,
  COUNT(e.expense_id)                                                                   AS tx_count,
  SUM(CASE WHEN e.is_refund = 'Y' THEN 1 ELSE 0 END)                                    AS refund_count,
  NVL(ROUND(SUM(CASE WHEN e.amount_inr > 0 THEN e.amount_inr ELSE 0 END), 2), 0)        AS gross_spend_inr,
  NVL(ROUND(SUM(CASE WHEN e.amount_inr < 0 THEN ABS(e.amount_inr) ELSE 0 END), 2), 0)   AS total_refunds_inr,
  NVL(ROUND(SUM(e.amount_inr), 2), 0)                                                   AS net_spend_inr,
  b.monthly_limit_inr,
  ROUND(NVL(SUM(e.amount_inr), 0) - b.monthly_limit_inr, 2)                             AS budget_variance_inr,
  CASE
    WHEN b.monthly_limit_inr > 0
      THEN ROUND((NVL(SUM(e.amount_inr), 0) / b.monthly_limit_inr) * 100, 1)
    ELSE 0
  END                                                                                   AS utilization_pct,
  CASE
    WHEN NVL(SUM(e.amount_inr), 0) > b.monthly_limit_inr
      THEN 'BREACHED'
    WHEN b.monthly_limit_inr > 0
         AND (NVL(SUM(e.amount_inr), 0) / b.monthly_limit_inr) * 100 >= b.warning_pct
      THEN 'NEAR_LIMIT'
    ELSE 'WITHIN_BUDGET'
  END                                                                                   AS budget_status
FROM fact_monthly_budget b
JOIN dim_category c
  ON c.category_id = b.category_id
LEFT JOIN fact_expenses e
  ON e.year_month  = b.year_month
 AND e.category_id = b.category_id
GROUP BY
  b.year_month,
  c.category_id,
  c.category_name,
  c.budget_group,
  c.is_essential,
  b.monthly_limit_inr,
  b.warning_pct;

-- ----------------------------------------------------------------------------
-- VIEW 2: VW_EDGE_CASE_AUDIT
-- Grain : 1 row per YEAR_MONTH — audits refunds, auto-categorised rows,
--         month-end boundary coverage, and Gross - Refunds = Net reconciliation.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_edge_case_audit AS
SELECT
  d.year_month,
  COUNT(e.expense_id)                                                                   AS cleaned_row_count,
  SUM(CASE WHEN e.is_refund = 'N' THEN 1 ELSE 0 END)                                    AS debit_row_count,
  SUM(CASE WHEN e.is_refund = 'Y' THEN 1 ELSE 0 END)                                    AS refund_row_count,
  SUM(CASE WHEN e.was_uncategorised = 'Y' THEN 1 ELSE 0 END)                            AS auto_categorised_count,
  SUM(CASE WHEN d.is_month_end = 'Y' THEN 1 ELSE 0 END)                                 AS month_end_tx_count,
  MAX(CASE WHEN d.is_month_end = 'Y' THEN d.calendar_date END)                          AS verified_month_end_date,
  ROUND(SUM(CASE WHEN e.amount_inr > 0 THEN e.amount_inr ELSE 0 END), 2)                AS gross_spend_inr,
  ROUND(SUM(CASE WHEN e.amount_inr < 0 THEN ABS(e.amount_inr) ELSE 0 END), 2)           AS total_refunds_inr,
  ROUND(SUM(e.amount_inr), 2)                                                           AS net_spend_inr,
  ROUND(
    SUM(e.amount_inr) - (
      SUM(CASE WHEN e.amount_inr > 0 THEN e.amount_inr ELSE 0 END) -
      SUM(CASE WHEN e.amount_inr < 0 THEN ABS(e.amount_inr) ELSE 0 END)
    ),
    2
  )                                                                                     AS reconciliation_variance_inr
FROM fact_expenses e
JOIN dim_date d
  ON d.date_key = e.date_key
GROUP BY d.year_month;

-- ============================================================================
-- VERIFICATION & ANALYTICAL QUERIES
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Query 1: Executive 12-Month KPI Reconciliation Summary
-- Expected: 510 rows | Gross 1,075,511 | Refunds 23,916 | Net 1,051,595 |
--           Budget 1,056,000 | Util 99.6% | 32 Breaches | Variance 0.00
-- ----------------------------------------------------------------------------
SELECT
  SUM(tx_count)                                                          AS total_transactions,
  SUM(refund_count)                                                      AS total_refund_entries,
  ROUND(SUM(gross_spend_inr), 2)                                         AS total_gross_spend_inr,
  ROUND(SUM(total_refunds_inr), 2)                                       AS total_refunds_inr,
  ROUND(SUM(net_spend_inr), 2)                                           AS total_net_spend_inr,
  ROUND(SUM(monthly_limit_inr), 2)                                       AS total_allocated_budget_inr,
  ROUND(SUM(net_spend_inr) - SUM(monthly_limit_inr), 2)                  AS overall_budget_variance_inr,
  ROUND((SUM(net_spend_inr) / SUM(monthly_limit_inr)) * 100, 1)          AS overall_utilization_pct,
  SUM(CASE WHEN budget_status = 'BREACHED' THEN 1 ELSE 0 END)            AS category_month_breach_count,
  ROUND(
    SUM(net_spend_inr) - (SUM(gross_spend_inr) - SUM(total_refunds_inr)),
    2
  )                                                                      AS ledger_reconciliation_variance
FROM vw_monthly_budget_performance;

-- ----------------------------------------------------------------------------
-- Query 2: Annual Category Performance, Share %, and Breach Frequency
-- ----------------------------------------------------------------------------
SELECT
  category_name,
  budget_group,
  SUM(tx_count)                                                          AS tx_count,
  ROUND(SUM(gross_spend_inr), 2)                                         AS gross_spend_inr,
  ROUND(SUM(total_refunds_inr), 2)                                       AS refunds_inr,
  ROUND(SUM(net_spend_inr), 2)                                           AS net_spend_inr,
  ROUND(SUM(monthly_limit_inr), 2)                                       AS annual_budget_inr,
  ROUND(SUM(net_spend_inr) - SUM(monthly_limit_inr), 2)                  AS annual_variance_inr,
  ROUND((SUM(net_spend_inr) / SUM(monthly_limit_inr)) * 100, 1)          AS annual_utilization_pct,
  ROUND(
    (SUM(net_spend_inr) / SUM(SUM(net_spend_inr)) OVER ()) * 100,
    1
  )                                                                      AS net_spend_share_pct,
  SUM(CASE WHEN budget_status = 'BREACHED' THEN 1 ELSE 0 END)            AS months_breached
FROM vw_monthly_budget_performance
GROUP BY category_name, budget_group
ORDER BY net_spend_inr DESC;

-- ----------------------------------------------------------------------------
-- Query 3: Budget Breach Audit Drill-Down (Ordered by Highest Overrun INR)
-- ----------------------------------------------------------------------------
SELECT
  l.year_month,
  c.category_name,
  l.gross_spend_inr,
  l.refunds_inr,
  l.net_spend_inr,
  l.monthly_limit_inr,
  l.variance_inr                                                         AS overrun_inr,
  l.utilization_pct,
  l.alert_status,
  l.alert_message
FROM budget_alert_log l
JOIN dim_category c
  ON c.category_id = l.category_id
WHERE l.alert_status = 'BREACHED'
ORDER BY l.variance_inr DESC, l.year_month;

-- ----------------------------------------------------------------------------
-- Query 4: Monthly Trend & Aggregate Monthly Breach Summary (12 Cycles)
-- ----------------------------------------------------------------------------
SELECT
  year_month,
  SUM(tx_count)                                                          AS tx_count,
  ROUND(SUM(gross_spend_inr), 2)                                         AS gross_spend_inr,
  ROUND(SUM(total_refunds_inr), 2)                                       AS refunds_inr,
  ROUND(SUM(net_spend_inr), 2)                                           AS net_spend_inr,
  ROUND(SUM(monthly_limit_inr), 2)                                       AS monthly_budget_inr,
  ROUND(SUM(net_spend_inr) - SUM(monthly_limit_inr), 2)                  AS monthly_variance_inr,
  CASE
    WHEN SUM(net_spend_inr) > SUM(monthly_limit_inr) THEN 'OVER_BUDGET'
    ELSE 'WITHIN_BUDGET'
  END                                                                    AS month_status,
  SUM(CASE WHEN budget_status = 'BREACHED' THEN 1 ELSE 0 END)            AS breached_categories
FROM vw_monthly_budget_performance
GROUP BY year_month
ORDER BY year_month;

-- ----------------------------------------------------------------------------
-- Query 5: Month-End Boundary Date & Edge-Case Reconciliation Verification
-- Verifies all 12 month-end dates (2025-12-31, 2026-01-31, 2026-02-28, ..., 2026-11-30)
-- and confirms INR 0.00 arithmetic reconciliation variance per month.
-- ----------------------------------------------------------------------------
SELECT
  year_month,
  cleaned_row_count,
  debit_row_count,
  refund_row_count,
  auto_categorised_count,
  month_end_tx_count,
  TO_CHAR(verified_month_end_date, 'YYYY-MM-DD')                         AS verified_month_end_date,
  gross_spend_inr,
  total_refunds_inr,
  net_spend_inr,
  reconciliation_variance_inr
FROM vw_edge_case_audit
ORDER BY year_month;

-- ----------------------------------------------------------------------------
-- Query 6: Explicit Month-End Boundary Transactions Detail
-- ----------------------------------------------------------------------------
SELECT
  TO_CHAR(d.calendar_date, 'YYYY-MM-DD')                                 AS tx_date,
  d.day_name,
  c.category_name,
  e.description,
  e.amount_inr,
  e.was_uncategorised
FROM fact_expenses e
JOIN dim_date d
  ON d.date_key = e.date_key
JOIN dim_category c
  ON c.category_id = e.category_id
WHERE d.is_month_end = 'Y'
ORDER BY d.calendar_date, e.expense_id;
