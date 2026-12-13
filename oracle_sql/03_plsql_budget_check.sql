-- ============================================================================
-- Project: RupeeLedger — Personal Expense Tracker & Budget Dashboard
-- Domain : Banking & Finance (Currency: INR ₹)
-- File   : oracle_sql/03_plsql_budget_check.sql
-- Purpose: PL/SQL Function (Net Spend), Stored Procedure (Budget Breach Audit),
--          and BEFORE INSERT Trigger on FACT_EXPENSES
-- Target : Oracle Database 19c / 21c / 23ai / Oracle XE / Oracle Live SQL
-- ============================================================================

SET SERVEROUTPUT ON SIZE UNLIMITED;

-- ----------------------------------------------------------------------------
-- 1. PL/SQL Function: fn_get_category_net_spend
--    Returns net INR spend (positive debits + negative refunds) for a given
--    YEAR_MONTH ('YYYY-MM') and CATEGORY_ID. Returns 0.00 if no rows exist.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_get_category_net_spend (
  p_year_month  IN VARCHAR2,
  p_category_id IN NUMBER
) RETURN NUMBER IS
  v_net_spend NUMBER(12, 2) := 0;
BEGIN
  SELECT NVL(ROUND(SUM(amount_inr), 2), 0)
    INTO v_net_spend
    FROM fact_expenses
   WHERE year_month  = p_year_month
     AND category_id = p_category_id;

  RETURN v_net_spend;
EXCEPTION
  WHEN NO_DATA_FOUND THEN
    RETURN 0;
END fn_get_category_net_spend;
/

-- ----------------------------------------------------------------------------
-- 2. PL/SQL Stored Procedure: sp_check_monthly_budget
--    Evaluates actual net spend against FACT_MONTHLY_BUDGET for either a single
--    YEAR_MONTH (e.g. '2026-03') or ALL 12 loaded months when p_year_month IS NULL.
--    Classifies each (YEAR_MONTH, CATEGORY_ID) as:
--      - 'BREACHED'      : utilization_pct > 100%
--      - 'NEAR_LIMIT'    : utilization_pct >= WARNING_PCT (80%) and <= 100%
--      - 'WITHIN_BUDGET' : utilization_pct < WARNING_PCT (80%)
--    Idempotent: replaces prior log snapshots for the evaluated period(s).
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_check_monthly_budget (
  p_year_month IN VARCHAR2 DEFAULT NULL
) IS
  v_breach_count     PLS_INTEGER := 0;
  v_near_limit_count PLS_INTEGER := 0;
  v_within_count     PLS_INTEGER := 0;

  CURSOR c_budget_eval IS
    SELECT
      b.year_month,
      b.category_id,
      c.category_name,
      b.monthly_limit_inr,
      b.warning_pct,
      NVL(ROUND(SUM(CASE WHEN e.amount_inr > 0 THEN e.amount_inr ELSE 0 END), 2), 0)          AS gross_spend_inr,
      NVL(ROUND(SUM(CASE WHEN e.amount_inr < 0 THEN ABS(e.amount_inr) ELSE 0 END), 2), 0)     AS refunds_inr,
      fn_get_category_net_spend(b.year_month, b.category_id)                                  AS net_spend_inr
    FROM fact_monthly_budget b
    JOIN dim_category c
      ON c.category_id = b.category_id
    LEFT JOIN fact_expenses e
      ON e.year_month  = b.year_month
     AND e.category_id = b.category_id
    WHERE (p_year_month IS NULL OR b.year_month = p_year_month)
    GROUP BY
      b.year_month,
      b.category_id,
      c.category_name,
      b.monthly_limit_inr,
      b.warning_pct
    ORDER BY
      b.year_month,
      b.category_id;

  v_variance_inr   NUMBER(12, 2);
  v_util_pct       NUMBER(7, 2);
  v_status         VARCHAR2(20);
  v_message        VARCHAR2(250);
BEGIN
  -- Clear prior audit snapshot for the requested scope to keep reruns idempotent
  IF p_year_month IS NULL THEN
    DELETE FROM budget_alert_log;
  ELSE
    DELETE FROM budget_alert_log
     WHERE year_month = p_year_month;
  END IF;

  FOR rec IN c_budget_eval LOOP
    v_variance_inr := ROUND(rec.net_spend_inr - rec.monthly_limit_inr, 2);

    IF rec.monthly_limit_inr > 0 THEN
      v_util_pct := ROUND((rec.net_spend_inr / rec.monthly_limit_inr) * 100, 2);
    ELSE
      v_util_pct := 0;
    END IF;

    IF v_util_pct > 100 THEN
      v_status := 'BREACHED';
      v_breach_count := v_breach_count + 1;
      v_message := rec.category_name || ' exceeded ' || rec.year_month ||
                   ' ceiling by INR ' || TO_CHAR(v_variance_inr, 'FM99,99,990.00') ||
                   ' (' || TO_CHAR(v_util_pct, 'FM990.0') || '% utilized).';
    ELSIF v_util_pct >= rec.warning_pct THEN
      v_status := 'NEAR_LIMIT';
      v_near_limit_count := v_near_limit_count + 1;
      v_message := rec.category_name || ' reached ' || TO_CHAR(v_util_pct, 'FM990.0') ||
                   '% of ' || rec.year_month || ' limit (INR ' ||
                   TO_CHAR(ABS(v_variance_inr), 'FM99,99,990.00') || ' remaining).';
    ELSE
      v_status := 'WITHIN_BUDGET';
      v_within_count := v_within_count + 1;
      v_message := rec.category_name || ' is within ' || rec.year_month ||
                   ' budget at ' || TO_CHAR(v_util_pct, 'FM990.0') || '% utilization.';
    END IF;

    INSERT INTO budget_alert_log (
      year_month,
      category_id,
      gross_spend_inr,
      refunds_inr,
      net_spend_inr,
      monthly_limit_inr,
      variance_inr,
      utilization_pct,
      alert_status,
      alert_message,
      checked_at
    ) VALUES (
      rec.year_month,
      rec.category_id,
      rec.gross_spend_inr,
      rec.refunds_inr,
      rec.net_spend_inr,
      rec.monthly_limit_inr,
      v_variance_inr,
      v_util_pct,
      v_status,
      v_message,
      SYSTIMESTAMP
    );
  END LOOP;

  COMMIT;

  DBMS_OUTPUT.PUT_LINE(
    'sp_check_monthly_budget completed (' || NVL(p_year_month, 'ALL 12 MONTHS') ||
    ') -> BREACHED: ' || v_breach_count ||
    ' | NEAR_LIMIT: ' || v_near_limit_count ||
    ' | WITHIN_BUDGET: ' || v_within_count
  );
EXCEPTION
  WHEN OTHERS THEN
    ROLLBACK;
    RAISE;
END sp_check_monthly_budget;
/

-- ----------------------------------------------------------------------------
-- 3. BEFORE INSERT Trigger: trg_fact_expenses_bi
--    Enforces INR transaction integrity at write time without querying
--    FACT_EXPENSES (preventing ORA-04091 mutating-table errors on bulk loads):
--      a) Rejects zero-amount or null-date transactions
--      b) Derives DATE_KEY (YYYYMMDD) and YEAR_MONTH (YYYY-MM) from TX_DATE
--      c) Synchronizes IS_REFUND ('Y'/'N') and TRANSACTION_TYPE ('REFUND'/'EXPENSE')
--         directly from the algebraic sign of AMOUNT_INR
--      d) Trims DESCRIPTION and normalizes optional flags/timestamps
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_fact_expenses_bi
  BEFORE INSERT ON fact_expenses
  FOR EACH ROW
BEGIN
  IF :NEW.tx_date IS NULL THEN
    RAISE_APPLICATION_ERROR(-20001, 'FACT_EXPENSES.TX_DATE cannot be NULL.');
  END IF;

  IF :NEW.amount_inr IS NULL OR :NEW.amount_inr = 0 THEN
    RAISE_APPLICATION_ERROR(-20002, 'FACT_EXPENSES.AMOUNT_INR must be a non-zero INR amount.');
  END IF;

  :NEW.description := TRIM(:NEW.description);
  IF :NEW.description IS NULL OR LENGTH(:NEW.description) < 2 THEN
    RAISE_APPLICATION_ERROR(-20003, 'FACT_EXPENSES.DESCRIPTION must be at least 2 characters.');
  END IF;

  -- Round to 2 decimal places (paise precision)
  :NEW.amount_inr := ROUND(:NEW.amount_inr, 2);

  -- Auto-derive calendar foreign key and YYYY-MM slice key from TX_DATE
  :NEW.date_key   := TO_NUMBER(TO_CHAR(:NEW.tx_date, 'YYYYMMDD'));
  :NEW.year_month := TO_CHAR(:NEW.tx_date, 'YYYY-MM');

  -- Guarantee sign/flag consistency for positive debits vs. negative refunds
  IF :NEW.amount_inr < 0 THEN
    :NEW.is_refund        := 'Y';
    :NEW.transaction_type := 'REFUND';
  ELSE
    :NEW.is_refund        := 'N';
    :NEW.transaction_type := 'EXPENSE';
  END IF;

  :NEW.was_uncategorised := NVL(UPPER(TRIM(:NEW.was_uncategorised)), 'N');
  IF :NEW.was_uncategorised NOT IN ('Y', 'N') THEN
    :NEW.was_uncategorised := 'N';
  END IF;

  :NEW.source_channel := NVL(TRIM(:NEW.source_channel), 'MANUAL');
  :NEW.created_at     := NVL(:NEW.created_at, SYSTIMESTAMP);
END trg_fact_expenses_bi;
/

-- ----------------------------------------------------------------------------
-- 4. Execute Full 12-Month Budget Audit to Populate BUDGET_ALERT_LOG
--    Expected across 96 category-months: 32 BREACHED | 36 NEAR_LIMIT | 28 WITHIN_BUDGET
-- ----------------------------------------------------------------------------
BEGIN
  sp_check_monthly_budget(NULL);
END;
/
