"""
RupeeLedger — Standalone Monthly Reconciliation & Budget Breach Verifier
Domain: Banking & Finance (Currency: INR ₹)

Independently audits raw source CSV totals against cleaned ETL outputs and runs
explicit PASS/FAIL assertions covering:
  1. Zero off-by-one-month drift across 28/30/31st & 23:59:59 / 00:00:00 boundaries
  2. Normalization of missing / blank / whitespace / NULL / N/A / uncategorized / Unknown values
  3. Refund sign integrity (negative amounts separated from gross spend)
  4. Exact monthly reconciliation (Cleaned Net == Raw Net - Duplicate Net, variance <= ₹0.01)
  5. Monthly ceiling and category-level budget breach detection (BREACHED / NEAR_LIMIT / WITHIN_BUDGET)

Uses Pandas when installed, with a seamless Python standard-library fallback.

Usage:
    python reconcile_check.py
    python reconcile_check.py --raw sample_expenses.csv --cleaned cleaned_expenses.csv
"""

from __future__ import annotations

import argparse
import calendar
import csv
import sys
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import pandas as pd  # type: ignore

    HAS_PANDAS = True
except ImportError:
    pd = None  # type: ignore
    HAS_PANDAS = False

from expense_pipeline import (
    BASE_DIR,
    CLEANED_CSV_PATH,
    MONTHLY_BUDGETS,
    SAMPLE_CSV_PATH,
    TOTAL_MONTHLY_BUDGET_INR,
    UNCATEGORISED_TOKENS,
    classify_budget_status,
    clean_and_reconcile,
    parse_local_timestamps,
    parse_single_local_timestamp,
)


def _r2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _run_assertions_stdlib(
    raw_rows: List[Dict[str, str]],
    cleaned_rows: List[Dict[str, Any]],
    allow_auto_categorised: bool = False,
) -> Tuple[bool, List[Tuple[str, bool, str]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    checks: List[Tuple[str, bool, str]] = []
    has_tx_id = bool(raw_rows) and ("tx_id" in raw_rows[0])

    raw_parsed = []
    seen = set()
    raw_nondup = []
    raw_dups = []

    for r in raw_rows:
        dt = parse_single_local_timestamp(r["date"])
        tx_date = dt.strftime("%Y-%m-%d")
        ym = dt.strftime("%Y-%m")
        last_day = calendar.monthrange(dt.year, dt.month)[1]
        desc = str(r.get("description", "")).strip()
        amt = _r2(Decimal(str(r.get("amount", "0")).strip()))
        item = {
            "parsed_dt": dt,
            "tx_date": tx_date,
            "month": ym,
            "is_month_end": dt.day == last_day,
            "description": desc,
            "category": str(r.get("category", "") or "").strip(),
            "amount": amt,
        }
        raw_parsed.append(item)
        key = (dt, desc, amt) if has_tx_id else (tx_date, desc, amt)
        if key in seen:
            raw_dups.append(item)
        else:
            seen.add(key)
            raw_nondup.append(item)

    clean_parsed = []
    for r in cleaned_rows:
        dt = parse_single_local_timestamp(str(r["date"]))
        ym = dt.strftime("%Y-%m")
        last_day = calendar.monthrange(dt.year, dt.month)[1]
        amt = _r2(Decimal(str(r["amount"]).strip()))
        is_ref = str(r["is_refund"]).strip().lower() in {"true", "1", "yes"}
        was_unc = str(r["was_uncategorised"]).strip().lower() in {"true", "1", "yes"}
        clean_parsed.append(
            {
                "parsed_dt": dt,
                "month": ym,
                "is_month_end": dt.day == last_day,
                "category": str(r.get("category", "") or "").strip(),
                "amount": amt,
                "is_refund": is_ref,
                "was_uncategorised": was_unc,
            }
        )

    # 1. Row count conservation
    expected_rows = len(raw_parsed) - len(raw_dups)
    checks.append(
        (
            "Row Count Conservation",
            len(clean_parsed) == expected_rows,
            f"Raw={len(raw_parsed)}, Duplicates={len(raw_dups)}, Cleaned={len(clean_parsed)} (Expected {expected_rows})",
        )
    )

    # 2. Month-end boundary date integrity
    raw_months = sorted({r["month"] for r in raw_nondup})
    clean_months = sorted({r["month"] for r in clean_parsed})
    raw_me = {m: sum(1 for r in raw_nondup if r["month"] == m and r["is_month_end"]) for m in raw_months}
    clean_me = {m: sum(1 for r in clean_parsed if r["month"] == m and r["is_month_end"]) for m in clean_months}
    boundary_ok = (raw_months == clean_months) and (raw_me == clean_me)
    checks.append(
        (
            "Month-End Boundary Date Integrity (28/30/31st & 23:59/00:00)",
            boundary_ok,
            f"Months={len(clean_months)}, Month-end rows preserved={sum(clean_me.values())}",
        )
    )

    # 3. Uncategorised normalization audit
    expected_uncat = sum(
        1
        for r in raw_nondup
        if (r["category"].lower() in UNCATEGORISED_TOKENS) or (r["category"] not in MONTHLY_BUDGETS)
    )
    logged_uncat = sum(1 for r in clean_parsed if r["was_uncategorised"])
    dirty_tokens = {"", "null", "none", "n/a", "na", "nan", "uncategorized", "unknown"}
    no_dirty_cats = not any(r["category"].lower() in dirty_tokens for r in clean_parsed)
    if allow_auto_categorised:
        uncat_ok = (logged_uncat == expected_uncat) and no_dirty_cats
    else:
        bucket_uncat = sum(1 for r in clean_parsed if r["category"] == "Uncategorised")
        uncat_ok = (logged_uncat == expected_uncat) and (bucket_uncat == expected_uncat) and no_dirty_cats
    checks.append(
        (
            "Uncategorised Value Normalization",
            uncat_ok,
            f"Detected={expected_uncat}, Logged={logged_uncat}, Dirty labels remaining={0 if no_dirty_cats else 'FAIL'}",
        )
    )

    # 4. Refund sign integrity
    refund_sign_ok = all((r["amount"] < 0) == r["is_refund"] for r in clean_parsed)
    refund_cnt = sum(1 for r in clean_parsed if r["is_refund"])
    refund_total = float(sum((-r["amount"] for r in clean_parsed if r["is_refund"]), Decimal("0.00")))
    checks.append(
        (
            "Refund Sign & Separation Integrity",
            refund_sign_ok,
            f"Refund rows={refund_cnt}, Total Credits=INR {refund_total:,.2f}",
        )
    )

    # 5. Monthly reconciliation
    monthly_rows = []
    max_recon_var = Decimal("0.00")
    max_ident_diff = Decimal("0.00")
    for ym in clean_months:
        r_raw = [r for r in raw_parsed if r["month"] == ym]
        r_dup = [r for r in raw_dups if r["month"] == ym]
        r_cln = [r for r in clean_parsed if r["month"] == ym]

        raw_net = _r2(sum((r["amount"] for r in r_raw), Decimal("0.00")))
        dup_net = _r2(sum((r["amount"] for r in r_dup), Decimal("0.00")))
        gross = _r2(sum((r["amount"] for r in r_cln if r["amount"] > 0), Decimal("0.00")))
        refunds = _r2(sum((-r["amount"] for r in r_cln if r["amount"] < 0), Decimal("0.00")))
        net = _r2(sum((r["amount"] for r in r_cln), Decimal("0.00")))
        uncat_rows = sum(1 for r in r_cln if r["was_uncategorised"])
        uncat_net = _r2(sum((r["amount"] for r in r_cln if r["was_uncategorised"]), Decimal("0.00")))
        me_rows = sum(1 for r in r_cln if r["is_month_end"])

        expected_net = _r2(raw_net - dup_net)
        recon_var = _r2(net - expected_net)
        ident_diff = _r2(net - (gross - refunds))
        max_recon_var = max(max_recon_var, abs(recon_var))
        max_ident_diff = max(max_ident_diff, abs(ident_diff))

        b_dec = Decimal(f"{TOTAL_MONTHLY_BUDGET_INR:.2f}")
        b_var = _r2(net - b_dec)
        util = round(float(net / b_dec) * 100.0, 1)
        status = classify_budget_status(float(net), TOTAL_MONTHLY_BUDGET_INR)

        monthly_rows.append(
            {
                "month": ym,
                "rows": len(r_cln),
                "gross_spend": float(gross),
                "refunds": float(refunds),
                "net_spend": float(net),
                "uncat_rows": uncat_rows,
                "uncat_net": float(uncat_net),
                "month_end_rows": me_rows,
                "monthly_budget": TOTAL_MONTHLY_BUDGET_INR,
                "budget_variance": float(b_var),
                "utilization_pct": util,
                "budget_status": status,
                "recon_variance": float(recon_var),
            }
        )

    recon_ok = (max_recon_var <= Decimal("0.01")) and (max_ident_diff <= Decimal("0.01"))
    checks.append(
        (
            "Monthly Source CSV Reconciliation (INR 0.00 Tolerance)",
            recon_ok,
            f"Max Recon Variance=INR {float(max_recon_var):.2f} | Max (Gross-Refunds-Net) Diff=INR {float(max_ident_diff):.2f}",
        )
    )

    breach_rows = []
    for ym in clean_months:
        m_rows = [r for r in clean_parsed if r["month"] == ym]
        for cat, limit in MONTHLY_BUDGETS.items():
            c_rows = [r for r in m_rows if r["category"] == cat]
            net = float(_r2(sum((r["amount"] for r in c_rows), Decimal("0.00"))))
            gross = float(_r2(sum((r["amount"] for r in c_rows if r["amount"] > 0), Decimal("0.00"))))
            ref = float(_r2(sum((-r["amount"] for r in c_rows if r["amount"] < 0), Decimal("0.00"))))
            var = round(net - limit, 2)
            util = round((net / limit) * 100.0, 1)
            breach_rows.append(
                {
                    "month": ym,
                    "category": cat,
                    "gross_spend": gross,
                    "refunds": ref,
                    "net_spend": net,
                    "budget_limit": limit,
                    "variance": var,
                    "utilization_pct": util,
                    "status": classify_budget_status(net, limit),
                }
            )

    return all(ok for _, ok, _ in checks), checks, monthly_rows, breach_rows


def run_assertions(
    raw_df: Any,
    cleaned_df: Any,
    allow_auto_categorised: bool = False,
) -> Tuple[bool, List[Tuple[str, bool, str]], Any, Any]:
    """Execute independent reconciliation and edge-case assertions."""
    if not HAS_PANDAS or isinstance(raw_df, list):
        return _run_assertions_stdlib(raw_df, cleaned_df, allow_auto_categorised=allow_auto_categorised)

    checks: List[Tuple[str, bool, str]] = []

    raw = raw_df.copy()
    raw["parsed_dt"] = parse_local_timestamps(raw["date"])
    raw["month"] = raw["parsed_dt"].dt.strftime("%Y-%m")
    raw["tx_date"] = raw["parsed_dt"].dt.strftime("%Y-%m-%d")
    raw["description"] = raw["description"].fillna("").astype(str).str.strip()
    raw["amount"] = pd.to_numeric(raw["amount"], errors="raise").round(2)

    dup_subset = ["parsed_dt", "description", "amount"] if "tx_id" in raw.columns else ["tx_date", "description", "amount"]
    raw_dups = raw[raw.duplicated(subset=dup_subset, keep="first")].copy()

    clean = cleaned_df.copy()
    clean["parsed_dt"] = parse_local_timestamps(clean["date"])
    clean["month"] = clean["parsed_dt"].dt.strftime("%Y-%m")
    clean["amount"] = pd.to_numeric(clean["amount"], errors="raise").round(2)
    clean["is_refund"] = clean["is_refund"].astype(str).str.lower().isin(["true", "1", "yes"])
    clean["was_uncategorised"] = clean["was_uncategorised"].astype(str).str.lower().isin(["true", "1", "yes"])

    expected_rows = len(raw) - len(raw_dups)
    checks.append(
        (
            "Row Count Conservation",
            len(clean) == expected_rows,
            f"Raw={len(raw)}, Duplicates={len(raw_dups)}, Cleaned={len(clean)} (Expected {expected_rows})",
        )
    )

    raw_months = sorted(raw["month"].unique().tolist())
    clean_months = sorted(clean["month"].unique().tolist())
    raw_month_end_counts = (
        raw[~raw.duplicated(subset=dup_subset, keep="first")]
        .groupby("month")["parsed_dt"]
        .apply(lambda s: int(s.dt.is_month_end.sum()))
    )
    clean_month_end_counts = clean.groupby("month")["parsed_dt"].apply(
        lambda s: int(s.dt.is_month_end.sum())
    )
    boundary_ok = (raw_months == clean_months) and raw_month_end_counts.equals(clean_month_end_counts)
    checks.append(
        (
            "Month-End Boundary Date Integrity (28/30/31st & 23:59/00:00)",
            boundary_ok,
            f"Months={len(clean_months)}, Month-end rows preserved={int(clean_month_end_counts.sum())}",
        )
    )

    raw_nondup = raw[~raw.duplicated(subset=dup_subset, keep="first")].copy()
    raw_cat_clean = raw_nondup["category"].fillna("").astype(str).str.strip()
    expected_uncat = int(
        (raw_cat_clean.str.lower().isin(UNCATEGORISED_TOKENS) | (~raw_cat_clean.isin(MONTHLY_BUDGETS.keys()))).sum()
    )
    logged_uncat = int(clean["was_uncategorised"].sum())
    no_dirty_cats = not clean["category"].fillna("").astype(str).str.strip().str.lower().isin(
        {"", "null", "none", "n/a", "na", "nan", "uncategorized", "unknown"}
    ).any()
    if allow_auto_categorised:
        uncat_ok = (logged_uncat == expected_uncat) and no_dirty_cats
    else:
        bucket_uncat = int((clean["category"] == "Uncategorised").sum())
        uncat_ok = (logged_uncat == expected_uncat) and (bucket_uncat == expected_uncat) and no_dirty_cats
    checks.append(
        (
            "Uncategorised Value Normalization",
            uncat_ok,
            f"Detected={expected_uncat}, Logged={logged_uncat}, Dirty labels remaining={0 if no_dirty_cats else 'FAIL'}",
        )
    )

    refund_sign_ok = bool(((clean["amount"] < 0) == clean["is_refund"]).all())
    refund_count = int(clean["is_refund"].sum())
    refund_total = round(float(clean.loc[clean["is_refund"], "amount"].abs().sum()), 2)
    checks.append(
        (
            "Refund Sign & Separation Integrity",
            refund_sign_ok,
            f"Refund rows={refund_count}, Total Credits=INR {refund_total:,.2f}",
        )
    )

    raw_m = raw.groupby("month")["amount"].agg(raw_net=lambda s: round(float(s.sum()), 2))
    dup_m = raw_dups.groupby("month")["amount"].agg(dup_net=lambda s: round(float(s.sum()), 2))
    clean_m = clean.groupby("month").agg(
        rows=("amount", "count"),
        gross_spend=("amount", lambda s: round(float(s[s > 0].sum()), 2)),
        refunds=("amount", lambda s: round(float(s[s < 0].abs().sum()), 2)),
        net_spend=("amount", lambda s: round(float(s.sum()), 2)),
        uncat_rows=("was_uncategorised", lambda s: int(s.sum())),
        uncat_net=("amount", lambda s: round(float(s[clean.loc[s.index, "was_uncategorised"]].sum()), 2)),
        month_end_rows=("parsed_dt", lambda s: int(s.dt.is_month_end.sum())),
    )
    monthly = raw_m.join(dup_m, how="left").join(clean_m, how="left").fillna({"dup_net": 0.0})
    monthly["expected_net"] = (monthly["raw_net"] - monthly["dup_net"]).round(2)
    monthly["recon_variance"] = (monthly["net_spend"] - monthly["expected_net"]).round(2)
    monthly["identity_diff"] = (monthly["net_spend"] - (monthly["gross_spend"] - monthly["refunds"])).round(2)
    monthly["monthly_budget"] = TOTAL_MONTHLY_BUDGET_INR
    monthly["budget_variance"] = (monthly["net_spend"] - monthly["monthly_budget"]).round(2)
    monthly["utilization_pct"] = ((monthly["net_spend"] / monthly["monthly_budget"]) * 100.0).round(1)
    monthly["budget_status"] = monthly.apply(
        lambda r: classify_budget_status(float(r["net_spend"]), float(r["monthly_budget"])),
        axis=1,
    )

    max_recon_var = float(monthly["recon_variance"].abs().max())
    max_ident_diff = float(monthly["identity_diff"].abs().max())
    recon_ok = (max_recon_var <= 0.01) and (max_ident_diff <= 0.01)
    checks.append(
        (
            "Monthly Source CSV Reconciliation (INR 0.00 Tolerance)",
            recon_ok,
            f"Max Recon Variance=INR {max_recon_var:.2f} | Max (Gross-Refunds-Net) Diff=INR {max_ident_diff:.2f}",
        )
    )

    breach_rows = []
    for ym in clean_months:
        m_df = clean[clean["month"] == ym]
        for cat, limit in MONTHLY_BUDGETS.items():
            c_df = m_df[m_df["category"] == cat]
            net = round(float(c_df["amount"].sum()), 2)
            gross = round(float(c_df.loc[c_df["amount"] > 0, "amount"].sum()), 2)
            ref = round(float(c_df.loc[c_df["amount"] < 0, "amount"].abs().sum()), 2)
            var = round(net - limit, 2)
            util = round((net / limit) * 100.0, 1)
            breach_rows.append(
                {
                    "month": ym,
                    "category": cat,
                    "gross_spend": gross,
                    "refunds": ref,
                    "net_spend": net,
                    "budget_limit": limit,
                    "variance": var,
                    "utilization_pct": util,
                    "status": classify_budget_status(net, limit),
                }
            )
    breach_df = pd.DataFrame(breach_rows)

    all_passed = all(status for _, status, _ in checks)
    return all_passed, checks, monthly, breach_df


def _format_table(rows: List[Dict[str, Any]], cols: List[str]) -> str:
    if not rows:
        return "None."
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) for c in cols}
    header = "  ".join(
        c.ljust(widths[c]) if c in ("month", "category", "status", "budget_status") else c.rjust(widths[c])
        for c in cols
    )
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append(
            "  ".join(
                str(r[c]).ljust(widths[c])
                if c in ("month", "category", "status", "budget_status")
                else str(r[c]).rjust(widths[c])
                for c in cols
            )
        )
    return "\n".join(lines)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify RupeeLedger monthly CSV reconciliation and budget breach assertions."
    )
    parser.add_argument(
        "--raw",
        type=Path,
        default=SAMPLE_CSV_PATH,
        help="Path to raw source CSV (default: sample_expenses.csv).",
    )
    parser.add_argument(
        "--cleaned",
        type=Path,
        default=None,
        help="Optional path to pre-generated cleaned CSV. If omitted, runs clean_and_reconcile() first.",
    )
    parser.add_argument(
        "--auto-categorise",
        action="store_true",
        help="Enable keyword auto-categorisation mode during check.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    raw_path = args.raw if args.raw.is_absolute() else (BASE_DIR / args.raw)
    if not raw_path.exists():
        print(f"[FAIL] Raw CSV not found: {raw_path}", file=sys.stderr)
        return 1

    if HAS_PANDAS:
        raw_data: Any = pd.read_csv(raw_path, keep_default_na=False)
    else:
        with raw_path.open("r", newline="", encoding="utf-8") as f:
            raw_data = list(csv.DictReader(f))

    if args.cleaned is not None:
        cleaned_path = args.cleaned if args.cleaned.is_absolute() else (BASE_DIR / args.cleaned)
        if not cleaned_path.exists():
            print(f"[FAIL] Cleaned CSV not found: {cleaned_path}", file=sys.stderr)
            return 1
        if HAS_PANDAS:
            cleaned_data: Any = pd.read_csv(cleaned_path, keep_default_na=False)
        else:
            with cleaned_path.open("r", newline="", encoding="utf-8") as f:
                cleaned_data = list(csv.DictReader(f))
    else:
        cleaned_data, _, _ = clean_and_reconcile(
            raw_data,
            auto_categorise_unknowns=bool(args.auto_categorise),
            cleaned_csv_path=CLEANED_CSV_PATH,
        )

    all_passed, checks, monthly_data, breach_data = run_assertions(
        raw_data,
        cleaned_data,
        allow_auto_categorised=bool(args.auto_categorise),
    )

    print("=" * 84)
    print(f"RUPEELEDGER RECONCILIATION AUDIT — SOURCE: {raw_path.name}")
    print("=" * 84)
    for name, passed, detail in checks:
        badge = "PASS" if passed else "FAIL"
        print(f"[{badge}] {name}: {detail}")

    print("\n--- MONTH-BY-MONTH RECONCILIATION & BUDGET STATUS ---")
    cols = [
        "rows",
        "gross_spend",
        "refunds",
        "net_spend",
        "uncat_rows",
        "uncat_net",
        "month_end_rows",
        "monthly_budget",
        "budget_variance",
        "utilization_pct",
        "budget_status",
        "recon_variance",
    ]
    if HAS_PANDAS and not isinstance(monthly_data, list):
        print(monthly_data[cols].to_string())
        breached_only = breach_data[breach_data["status"] == "BREACHED"].sort_values(
            by=["variance", "month"], ascending=[False, True]
        )
        print(f"\n--- CATEGORY-MONTH BUDGET BREACHES DETECTED ({len(breached_only)} of {len(breach_data)}) ---")
        print(breached_only.to_string(index=False) if not breached_only.empty else "None.")
    else:
        print(_format_table(monthly_data, ["month"] + cols))
        breached_only = sorted(
            [r for r in breach_data if r["status"] == "BREACHED"],
            key=lambda r: (-r["variance"], r["month"]),
        )
        print(f"\n--- CATEGORY-MONTH BUDGET BREACHES DETECTED ({len(breached_only)} of {len(breach_data)}) ---")
        print(
            _format_table(
                breached_only,
                ["month", "category", "gross_spend", "refunds", "net_spend", "budget_limit", "variance", "utilization_pct", "status"],
            )
        )

    print(
        "\n"
        + (
            "OVERALL RESULT: PASS (All reconciliation & edge-case checks verified)"
            if all_passed
            else "OVERALL RESULT: FAIL"
        )
    )
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
