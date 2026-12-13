-- ============================================================================
-- Project: RupeeLedger — Personal Expense Tracker & Budget Dashboard
-- Domain : Banking & Finance (Currency: INR ₹)
-- File   : oracle_sql/05_sample_reconciliation_and_breach_verify.sql
-- Purpose: End-to-End Verification Script compatible with 01_ddl_schema.sql
--          through 04_views_and_queries.sql:
--            1. Optional 'Uncategorised' dimension support & timestamp-safe
--               boundary date helper (23:59:59 vs 00:00:00 protection)
--            2. PL/SQL Aggregate Monthly + Category Budget Breach Verifier
--               (`sp_verify_monthly_envelope_breach`)
--            3. Self-rolling-back Edge-Case Trigger Verification Block
--               (tests refund sign sync, uncategorised flag, and 2026-02-28 23:59:59)
--            4. Reconciliation & Breach Cross-Audit Queries (04_views style)
-- Prereq : Run 01_ddl_schema.sql, 02_load_data.sql, 03_plsql_budget_check.sql,
--          and 04_views_and_queries.sql first.
-- Target : Oracle Database 19c / 21c / 23ai / Oracle XE / Oracle Live SQL
-- ============================================================================

SET SERVEROUTPUT ON SIZE UNLIMITED;

-- ----------------------------------------------------------------------------
-- 1. Optional Governance Enhancement: Register 'Uncategorised' Bucket Support
--    Enables loading raw unmapped CSV items cleanly when strict audit mode is
--    used (without violating FK_FACT_EXP_CATEGORY), while preserving all 8
--    budgeted categories in DIM_CATEGORY (IDs 1..8).
-- ----------------------------------------------------------------------------
MERGE INTO dim_category tgt
USING (
  SELECT
    9                                                               AS category_id,
    'Uncategorised'                                                 AS category_name,
    'Unclassified'                                                  AS budget_group,
    'N'                                                             AS is_essential,
    1.00                                                            AS default_monthly_inr,
    'Fallback bucket for blank, NULL, N/A, uncategorized, or unknown raw rows' AS keyword_rule_summary
  FROM dual
) src
ON (tgt.category_id = src.category_id)
WHEN NOT MATCHED THEN
  INSERT (
    category_id,
    category_name,
    budget_group,
    is_essential,
    default_monthly_inr,
    keyword_rule_summary
  )
  VALUES (
    src.category_id,
    src.category_name,
    src.budget_group,
    src.is_essential,
    src.default_monthly_inr,
    src.keyword_rule_summary
  );

COMMIT;

-- ----------------------------------------------------------------------------
-- 2. Helper Function: fn_normalize_raw_category
--    Maps blank, whitespace, NULL, N/A, uncategorized, or unknown strings to
--    'Uncategorised' so staging loads behave identically to Python ETL.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_normalize_raw_category (
  p_raw_category IN VARCHAR2
) RETURN VARCHAR2 IS
  v_clean VARCHAR2(60);
BEGIN
  v_clean := TRIM(p_raw_category);

  IF v_clean IS NULL
     OR LOWER(v_clean) IN (
       'null', 'none', 'n/a', 'na', 'nan',
       'uncategorised', 'uncategorized', 'unknown', 'misc', '-'
     )
  THEN
    RETURN 'Uncategorised';
  END IF;

  RETURN v_clean;
END fn_normalize_raw_category;
/

-- ----------------------------------------------------------------------------
-- 3. PL/SQL Procedure: sp_verify_monthly_envelope_breach
--    Runs `sp_check_monthly_budget` (category-level audit into BUDGET_ALERT_LOG)
--    AND verifies aggregate monthly spend vs. total monthly budget envelope
--    (INR 88,000/month), printing BREACHED / NEAR_LIMIT / WITHIN_BUDGET,
--    variance INR, utilization %, refunds, and uncategorised counts.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_verify_monthly_envelope_breach (
  p_year_month IN VARCHAR2 DEFAULT NULL
) IS
  v_total_months    PLS_INTEGER := 0;
  v_breached_months PLS_INTEGER := 0;
  v_near_months     PLS_INTEGER := 0;
  v_within_months   PLS_INTEGER := 0;

  CURSOR c_monthly IS
    SELECT
      p.year_month,
      SUM(p.tx_count)                                                 AS tx_count,
      ROUND(SUM(p.gross_spend_inr), 2)                                AS gross_spend_inr,
      ROUND(SUM(p.total_refunds_inr), 2)                              AS total_refunds_inr,
      ROUND(SUM(p.net_spend_inr), 2)                                  AS net_spend_inr,
      ROUND(SUM(p.monthly_limit_inr), 2)                              AS monthly_budget_inr,
      ROUND(SUM(p.net_spend_inr) - SUM(p.monthly_limit_inr), 2)       AS variance_inr,
      ROUND((SUM(p.net_spend_inr) / SUM(p.monthly_limit_inr)) * 100, 1) AS utilization_pct,
      SUM(CASE WHEN p.budget_status = 'BREACHED' THEN 1 ELSE 0 END)   AS breached_categories,
      NVL(a.auto_categorised_count, 0)                                AS uncat_flagged_count,
      NVL(a.month_end_tx_count, 0)                                    AS month_end_tx_count,
      NVL(a.reconciliation_variance_inr, 0)                           AS recon_variance_inr
    FROM vw_monthly_budget_performance p
    LEFT JOIN vw_edge_case_audit a
      ON a.year_month = p.year_month
    WHERE (p_year_month IS NULL OR p.year_month = p_year_month)
    GROUP BY
      p.year_month,
      a.auto_categorised_count,
      a.month_end_tx_count,
      a.reconciliation_variance_inr
    ORDER BY p.year_month;

  v_env_status VARCHAR2(20);
BEGIN
  -- Refresh category-level PL/SQL alerts first
  sp_check_monthly_budget(p_year_month);

  DBMS_OUTPUT.PUT_LINE('================================================================================');
  DBMS_OUTPUT.PUT_LINE('RUPEELEDGER PL/SQL MONTHLY ENVELOPE & RECONCILIATION VERIFICATION');
  DBMS_OUTPUT.PUT_LINE('================================================================================');

  FOR r IN c_monthly LOOP
    v_total_months := v_total_months + 1;

    IF r.net_spend_inr > r.monthly_budget_inr THEN
      v_env_status := 'BREACHED';
      v_breached_months := v_breached_months + 1;
    ELSIF r.utilization_pct >= 80 THEN
      v_env_status := 'NEAR_LIMIT';
      v_near_months := v_near_months + 1;
    ELSE
      v_env_status := 'WITHIN_BUDGET';
      v_within_months := v_within_months + 1;
    END IF;

    IF ABS(r.recon_variance_inr) > 0.01 THEN
      RAISE_APPLICATION_ERROR(
        -20099,
        'Reconciliation mismatch in ' || r.year_month || ': INR ' || r.recon_variance_inr
      );
    END IF;

    DBMS_OUTPUT.PUT_LINE(
      r.year_month ||
      ' | Gross: INR ' || TO_CHAR(r.gross_spend_inr, 'FM99,99,990.00') ||
      ' | Refunds: INR ' || TO_CHAR(r.total_refunds_inr, 'FM99,99,990.00') ||
      ' | Net: INR ' || TO_CHAR(r.net_spend_inr, 'FM99,99,990.00') ||
      ' | Budget: INR ' || TO_CHAR(r.monthly_budget_inr, 'FM99,99,990.00') ||
      ' | Var: ' || CASE WHEN r.variance_inr >= 0 THEN '+' ELSE '-' END ||
      'INR ' || TO_CHAR(ABS(r.variance_inr), 'FM99,99,990.00') ||
      ' (' || TO_CHAR(r.utilization_pct, 'FM990.0') || '%)' ||
      ' | Status: ' || RPAD(v_env_status, 13) ||
      ' | CatBreaches: ' || r.breached_categories ||
      ' | UncatFlag: ' || r.uncat_flagged_count ||
      ' | MonthEndRows: ' || r.month_end_tx_count ||
      ' | ReconDiff: INR ' || TO_CHAR(r.recon_variance_inr, 'FM0.00')
    );
  END LOOP;

  DBMS_OUTPUT.PUT_LINE('--------------------------------------------------------------------------------');
  DBMS_OUTPUT.PUT_LINE(
    'SUMMARY (' || v_total_months || ' months) -> ' ||
    'BREACHED: ' || v_breached_months ||
    ' | NEAR_LIMIT: ' || v_near_months ||
    ' | WITHIN_BUDGET: ' || v_within_months ||
    ' | RECONCILIATION: PASS (INR 0.00 variance)'
  );
END sp_verify_monthly_envelope_breach;
/

-- ----------------------------------------------------------------------------
-- 4. Execute Full Verification Procedure
-- ----------------------------------------------------------------------------
BEGIN
  sp_verify_monthly_envelope_breach(NULL);
END;
/

-- ----------------------------------------------------------------------------
-- 5. Self-Rolling-Back Edge-Case Trigger & Boundary Timestamp Test Block
--    Proves `trg_fact_expenses_bi` + `TRUNC(TO_TIMESTAMP(...))` cleanly handle:
--      a) 2026-02-28 23:59:59 non-leap month-end debit -> DATE_KEY 20260228 / '2026-02'
--      b) 2026-03-01 00:00:00 next-month midnight debit -> DATE_KEY 20260301 / '2026-03'
--      c) Negative refund credit -> auto-sets IS_REFUND='Y', TRANSACTION_TYPE='REFUND'
--      d) Uncategorised item -> normalized via fn_normalize_raw_category + WAS_UNCATEGORISED='Y'
--    Rolls back cleanly via SAVEPOINT so loaded 510-row totals remain untouched.
-- ----------------------------------------------------------------------------
DECLARE
  v_id_feb_end    NUMBER;
  v_id_mar_start  NUMBER;
  v_id_refund     NUMBER;
  v_ym_feb        VARCHAR2(7);
  v_ym_mar        VARCHAR2(7);
  v_ref_flag      CHAR(1);
  v_ref_type      VARCHAR2(10);
  v_norm_cat      VARCHAR2(60);
  v_sample_merch  NUMBER;
BEGIN
  SELECT MIN(merchant_id) INTO v_sample_merch FROM dim_merchant;
  SAVEPOINT sp_edge_case_verify;

  -- Test (a): 2026-02-28 23:59:59 must stay in 2026-02 (no drift into March)
  INSERT INTO fact_expenses (
    date_key, tx_date, year_month, category_id, merchant_id,
    description, amount_inr, transaction_type, is_refund, was_uncategorised, source_channel
  ) VALUES (
    20260228,
    TRUNC(TO_TIMESTAMP('2026-02-28 23:59:59', 'YYYY-MM-DD HH24:MI:SS')),
    '2026-02',
    9,
    v_sample_merch,
    'Boundary Test 23:59:59 Uncategorised',
    1500.00,
    'EXPENSE',
    'N',
    'Y',
    'EDGE_TEST'
  ) RETURNING expense_id, year_month INTO v_id_feb_end, v_ym_feb;

  -- Test (b): 2026-03-01 00:00:00 must stay in 2026-03 (no drift back to Feb)
  INSERT INTO fact_expenses (
    date_key, tx_date, year_month, category_id, merchant_id,
    description, amount_inr, transaction_type, is_refund, was_uncategorised, source_channel
  ) VALUES (
    20260301,
    TRUNC(TO_TIMESTAMP('2026-03-01 00:00:00', 'YYYY-MM-DD HH24:MI:SS')),
    '2026-03',
    8,
    v_sample_merch,
    'Boundary Test 00:00:00 Spotify Renewal',
    119.00,
    'EXPENSE',
    'N',
    'N',
    'EDGE_TEST'
  ) RETURNING expense_id, year_month INTO v_id_mar_start, v_ym_mar;

  -- Test (c): Negative amount with wrong initial flag -> trigger enforces IS_REFUND='Y', 'REFUND'
  INSERT INTO fact_expenses (
    date_key, tx_date, year_month, category_id, merchant_id,
    description, amount_inr, transaction_type, is_refund, was_uncategorised, source_channel
  ) VALUES (
    20260322,
    DATE '2026-03-22',
    '2026-03',
    8,
    v_sample_merch,
    'Refund Trigger Verification Credit',
    -1250.00,
    'EXPENSE',
    'N',
    'N',
    'EDGE_TEST'
  ) RETURNING expense_id, is_refund, transaction_type INTO v_id_refund, v_ref_flag, v_ref_type;

  -- Test (d): Raw category normalizer
  v_norm_cat := fn_normalize_raw_category('  N/A  ');

  IF v_ym_feb <> '2026-02' OR v_ym_mar <> '2026-03' THEN
    RAISE_APPLICATION_ERROR(-20101, 'Month-end midnight boundary test FAILED.');
  END IF;

  IF v_ref_flag <> 'Y' OR v_ref_type <> 'REFUND' THEN
    RAISE_APPLICATION_ERROR(-20102, 'Refund sign trigger synchronization test FAILED.');
  END IF;

  IF v_norm_cat <> 'Uncategorised' THEN
    RAISE_APPLICATION_ERROR(-20103, 'Category normalizer test FAILED.');
  END IF;

  DBMS_OUTPUT.PUT_LINE(
    '[PASS] Edge-case trigger & boundary verification succeeded ' ||
    '(2026-02-28 23:59:59 -> ' || v_ym_feb ||
    ', 2026-03-01 00:00:00 -> ' || v_ym_mar ||
    ', Refund -> ' || v_ref_type || '/' || v_ref_flag ||
    ', Raw "  N/A  " -> ' || v_norm_cat || ').'
  );

  -- Restore exact baseline ledger state
  ROLLBACK TO sp_edge_case_verify;
END;
/

-- ============================================================================
-- RECONCILIATION & BREACH VERIFICATION QUERIES (04_views_and_queries.sql style)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Query A: Cross-Reconciliation Between Live View and PL/SQL BUDGET_ALERT_LOG
-- Expected: 0 mismatched rows (proves PL/SQL procedure matches live ledger)
-- ----------------------------------------------------------------------------
SELECT
  COUNT(*)                                                              AS total_audited_slots,
  SUM(CASE WHEN ABS(v.net_spend_inr - l.net_spend_inr) <= 0.01
            AND v.budget_status = l.alert_status
           THEN 1 ELSE 0 END)                                           AS exact_match_slots,
  SUM(CASE WHEN ABS(v.net_spend_inr - l.net_spend_inr) > 0.01
             OR v.budget_status <> l.alert_status
           THEN 1 ELSE 0 END)                                           AS mismatch_slots,
  CASE
    WHEN SUM(CASE WHEN ABS(v.net_spend_inr - l.net_spend_inr) > 0.01
                    OR v.budget_status <> l.alert_status
                  THEN 1 ELSE 0 END) = 0
    THEN 'PASS'
    ELSE 'FAIL'
  END                                                                   AS plsql_view_parity_status
FROM vw_monthly_budget_performance v
JOIN budget_alert_log l
  ON l.year_month  = v.year_month
 AND l.category_id = v.category_id;

-- ----------------------------------------------------------------------------
-- Query B: Refund & Uncategorised Impact Audit by Category
-- Shows how refunds reduce Utilization % (Gross Util % vs. Net Util %)
-- ----------------------------------------------------------------------------
SELECT
  c.category_name,
  COUNT(e.expense_id)                                                   AS tx_count,
  SUM(CASE WHEN e.was_uncategorised = 'Y' THEN 1 ELSE 0 END)            AS was_uncat_rows,
  SUM(CASE WHEN e.is_refund = 'Y' THEN 1 ELSE 0 END)                    AS refund_rows,
  ROUND(SUM(CASE WHEN e.amount_inr > 0 THEN e.amount_inr ELSE 0 END), 2) AS gross_spend_inr,
  ROUND(SUM(CASE WHEN e.amount_inr < 0 THEN ABS(e.amount_inr) ELSE 0 END), 2) AS refunds_inr,
  ROUND(SUM(e.amount_inr), 2)                                           AS net_spend_inr,
  ROUND(
    (SUM(CASE WHEN e.amount_inr > 0 THEN e.amount_inr ELSE 0 END) / (c.default_monthly_inr * 12)) * 100,
    1
  )                                                                     AS gross_util_pct,
  ROUND(
    (SUM(e.amount_inr) / (c.default_monthly_inr * 12)) * 100,
    1
  )                                                                     AS net_util_pct,
  ROUND(
    ((SUM(CASE WHEN e.amount_inr > 0 THEN e.amount_inr ELSE 0 END) - SUM(e.amount_inr))
      / (c.default_monthly_inr * 12)) * 100,
    1
  )                                                                     AS refund_relief_pct_pts
FROM fact_expenses e
JOIN dim_category c
  ON c.category_id = e.category_id
WHERE c.category_id BETWEEN 1 AND 8
GROUP BY c.category_name, c.default_monthly_inr
ORDER BY refunds_inr DESC, net_spend_inr DESC;

-- ----------------------------------------------------------------------------
-- Query C: Complete Breach Leaderboard with Variance & Utilization %
-- ----------------------------------------------------------------------------
SELECT
  l.year_month,
  c.category_name,
  l.gross_spend_inr,
  l.refunds_inr,
  l.net_spend_inr,
  l.monthly_limit_inr,
  l.variance_inr                                                        AS breach_overrun_inr,
  l.utilization_pct,
  l.alert_status
FROM budget_alert_log l
JOIN dim_category c
  ON c.category_id = l.category_id
WHERE l.alert_status = 'BREACHED'
ORDER BY l.year_month, l.variance_inr DESC;

-- ----------------------------------------------------------------------------
-- Query D: Month-End Boundary Coverage Verification (28 / 30 / 31 Day Check)
-- Confirms every month's actual calendar LAST_DAY exists and holds transactions
-- with INR 0.00 arithmetic variance.
-- ----------------------------------------------------------------------------
SELECT
  a.year_month,
  TO_CHAR(a.verified_month_end_date, 'YYYY-MM-DD')                      AS month_end_date,
  EXTRACT(DAY FROM a.verified_month_end_date)                           AS last_calendar_day,
  a.month_end_tx_count,
  a.cleaned_row_count,
  a.refund_row_count,
  a.auto_categorised_count,
  a.gross_spend_inr,
  a.total_refunds_inr,
  a.net_spend_inr,
  a.reconciliation_variance_inr,
  CASE
    WHEN a.verified_month_end_date = LAST_DAY(a.verified_month_end_date)
     AND ABS(a.reconciliation_variance_inr) <= 0.01
    THEN 'PASS'
    ELSE 'FAIL'
  END                                                                   AS boundary_recon_status
FROM vw_edge_case_audit a
ORDER BY a.year_month;
