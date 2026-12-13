"""
RupeeLedger — Personal Expense Tracker & Budget Dashboard
Python ETL Pipeline, Edge-Case Reconciliation & SQLite Loader
Domain: Banking & Finance (Currency: INR ₹)

Capabilities:
  1. Loads either a provided CSV (`--input sample_expenses.csv`) or generates the
     deterministic 12-month synthetic dataset (`raw_expenses.csv`).
  2. Parses mixed date (`YYYY-MM-DD`) and timestamp (`YYYY-MM-DD HH:MM:SS`) values
     cleanly across month-end boundaries (`28`, `30`, `31`, `23:59:59`, `00:00:00`)
     without timezone or off-by-one-month drift.
  3. Normalizes missing / blank / whitespace / NULL / N/A / uncategorized / Unknown
     category values into `'Uncategorised'` while logging every affected row
     (`was_uncategorised = True`), with optional `--auto-categorise` keyword mapping.
  4. Separates refund/credit entries (`amount < 0` or `transaction_type in {REFUND, CREDIT}`)
     from gross spend while preserving algebraic sign for exact net monthly spend.
  5. Reconciles monthly totals against the raw source CSV with hard PASS/FAIL assertions
     and exports `cleaned_expenses.csv`, `reconciliation_summary.csv`,
     `data_quality_report.md`, and `expenses.db`.
  6. Uses Pandas/NumPy when installed, with a seamless Python standard-library
     fallback (`csv`, `datetime`, `decimal`, `sqlite3`) for zero-dependency execution.

Usage:
    # Run against the multi-month edge-case CSV (keeps 'Uncategorised' explicit)
    python expense_pipeline.py --input sample_expenses.csv

    # Run against sample_expenses.csv with keyword auto-categorisation enabled
    python expense_pipeline.py --input sample_expenses.csv --auto-categorise

    # Default 12-month warehouse generator + SQLite load (for dashboard_app.py)
    python expense_pipeline.py
"""

from __future__ import annotations

import argparse
import calendar
import csv
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import numpy as np  # type: ignore
    import pandas as pd  # type: ignore

    HAS_PANDAS = True
except ImportError:
    np = None  # type: ignore
    pd = None  # type: ignore
    HAS_PANDAS = False

BASE_DIR = Path(__file__).resolve().parent
RAW_CSV_PATH = BASE_DIR / "raw_expenses.csv"
SAMPLE_CSV_PATH = BASE_DIR / "sample_expenses.csv"
CLEANED_CSV_PATH = BASE_DIR / "cleaned_expenses.csv"
RECON_CSV_PATH = BASE_DIR / "reconciliation_summary.csv"
REPORT_MD_PATH = BASE_DIR / "data_quality_report.md"
SQLITE_DB_PATH = BASE_DIR / "expenses.db"

MONTHLY_BUDGETS: Dict[str, float] = {
    "Housing & Rent": 28000.0,
    "Groceries": 16500.0,
    "Dining & Food": 6500.0,
    "Utilities & Bills": 4500.0,
    "Transport & Fuel": 7200.0,
    "Shopping": 12000.0,
    "Healthcare": 3800.0,
    "Entertainment & Travel": 9500.0,
}

TOTAL_MONTHLY_BUDGET_INR: float = sum(MONTHLY_BUDGETS.values())  # INR 88,000.00
WARNING_UTILIZATION_PCT: float = 80.0

UNCATEGORISED_TOKENS = {
    "",
    "null",
    "none",
    "n/a",
    "na",
    "nan",
    "uncategorised",
    "uncategorized",
    "unknown",
    "misc",
    "-",
}

CATEGORY_KEYWORD_RULES: Dict[str, List[str]] = {
    "Housing & Rent": ["rent", "hra", "nobroker", "society", "maintenance", "urban company"],
    "Groceries": ["bigbasket", "blinkit", "zepto", "dmart", "grocery", "supermarket", "milk", "kirana"],
    "Dining & Food": ["swiggy", "zomato", "starbucks", "blue tokai", "third wave", "cafe", "restaurant", "bakery"],
    "Utilities & Bills": ["bescom", "tata power", "act fibernet", "airtel", "electricity", "broadband", "gas", "indane"],
    "Transport & Fuel": ["uber", "ola", "metro", "hpcl", "indianoil", "petrol", "fastag", "fuel", "airport drop"],
    "Shopping": ["amazon", "flipkart", "myntra", "croma", "decathlon", "nykaa", "electronics", "gift", "tailor", "hardware"],
    "Healthcare": ["apollo", "1mg", "pharmeasy", "practo", "cult.fit", "pharmacy", "diagnostic", "dental"],
    "Entertainment & Travel": ["bookmyshow", "pvr", "netflix", "spotify", "indigo", "makemytrip", "flight", "hotel", "concert"],
}

MERCHANT_CATALOG: Dict[str, List[Tuple[str, int, int]]] = {
    "Housing & Rent": [
        ("NoBroker Apartment Rent UPI", 24000, 24000),
        ("Society Maintenance Charges", 2800, 3500),
        ("Urban Company Home Cleaning", 1400, 2800),
    ],
    "Groceries": [
        ("BigBasket Weekly Groceries", 1450, 3400),
        ("Blinkit Fresh Produce & Milk", 480, 1350),
        ("Zepto Instant Grocery Order", 390, 1180),
        ("DMart Monthly Pantry Restock", 2200, 4600),
    ],
    "Dining & Food": [
        ("Swiggy Dinner Delivery", 380, 1250),
        ("Zomato Weekend Order", 450, 1480),
        ("Blue Tokai Coffee Roasters", 320, 780),
        ("Third Wave Coffee & Bakery", 340, 850),
        ("South Indian Filter Cafe", 260, 690),
    ],
    "Utilities & Bills": [
        ("BESCOM Electricity Bill", 1650, 2950),
        ("ACT Fibernet Broadband", 1179, 1179),
        ("Airtel Postpaid Mobile Plan", 707, 825),
        ("Indane Piped Gas Bill", 650, 1150),
    ],
    "Transport & Fuel": [
        ("Uber India City & Airport Rides", 240, 1150),
        ("HPCL Petrol Pump Fuel", 1200, 2650),
        ("Metro Rail Smart Card Recharge", 500, 1000),
        ("FASTag Highway Toll Recharge", 400, 950),
    ],
    "Shopping": [
        ("Amazon India Household & Tech", 899, 5499),
        ("Flipkart Electronics Accessory", 749, 4299),
        ("Myntra Apparel Order", 1199, 3899),
        ("Decathlon Sports Gear", 999, 3200),
    ],
    "Healthcare": [
        ("Apollo Pharmacy Prescription", 420, 1850),
        ("1mg Lab Diagnostic Test", 899, 2450),
        ("Cult.fit Wellness Membership", 1499, 1999),
        ("Practo Clinic Consultation", 750, 2200),
    ],
    "Entertainment & Travel": [
        ("BookMyShow PVR IMAX Tickets", 650, 1650),
        ("Netflix India Monthly Plan", 649, 649),
        ("IndiGo Domestic Flight Booking", 3800, 7600),
        ("MakeMyTrip Weekend Hotel Stay", 2900, 6800),
        ("Spotify Premium Individual", 119, 119),
    ],
}


def parse_single_local_timestamp(raw_value: str) -> datetime:
    """Parse a single wall-clock local date/timestamp string without timezone shift."""
    text = str(raw_value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return datetime.fromisoformat(text.replace("Z", ""))


def parse_local_timestamps(series: Any) -> Any:
    """
    Parse mixed date (`YYYY-MM-DD`) and timestamp (`YYYY-MM-DD HH:MM:SS`) strings
    strictly as timezone-naive local wall-clock datetimes so `23:59:59` and
    `00:00:00` month-end boundary entries never drift across calendar months.
    """
    if not HAS_PANDAS:
        return [parse_single_local_timestamp(v) for v in series]

    cleaned_strings = series.astype(str).str.strip()
    try:
        parsed = pd.to_datetime(cleaned_strings, format="mixed", errors="raise")
    except TypeError:
        parsed = pd.to_datetime(cleaned_strings, errors="raise")

    if getattr(parsed.dt, "tz", None) is not None:
        parsed = parsed.dt.tz_localize(None)
    return parsed


def classify_budget_status(net_spend: float, budget_limit: float) -> str:
    """Classify budget utilization into BREACHED, NEAR_LIMIT, or WITHIN_BUDGET."""
    if budget_limit <= 0:
        return "UNBUDGETED"
    util_pct = (net_spend / budget_limit) * 100.0
    if net_spend > budget_limit:
        return "BREACHED"
    if util_pct >= WARNING_UTILIZATION_PCT:
        return "NEAR_LIMIT"
    return "WITHIN_BUDGET"


def auto_categorise(description: str) -> str:
    """Assign a banking/finance category from merchant keywords, fallback 'Uncategorised'."""
    text = str(description).strip().lower()
    for category, keywords in CATEGORY_KEYWORD_RULES.items():
        if any(keyword in text for keyword in keywords):
            return category
    return "Uncategorised"


def _round2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def generate_raw_expenses(seed: int = 42) -> Any:
    """Generate ~524 raw INR expense rows spanning 12 months with deliberate edge cases."""
    if not HAS_PANDAS:
        raise RuntimeError(
            "Generating the 12-month synthetic dataset requires numpy and pandas. "
            "Install requirements (`pip install -r requirements.txt`) or pass `--input sample_expenses.csv`."
        )

    rng = np.random.default_rng(seed)
    records: List[Dict[str, object]] = []

    months = [
        (2025, 12),
        (2026, 1),
        (2026, 2),
        (2026, 3),
        (2026, 4),
        (2026, 5),
        (2026, 6),
        (2026, 7),
        (2026, 8),
        (2026, 9),
        (2026, 10),
        (2026, 11),
    ]

    variable_cats = [
        "Groceries",
        "Dining & Food",
        "Transport & Fuel",
        "Shopping",
        "Healthcare",
        "Entertainment & Travel",
    ]
    cat_probs = [0.24, 0.28, 0.17, 0.14, 0.08, 0.09]

    refund_templates = [
        ("Amazon India Order Return Refund", "Shopping", -1899.0),
        ("Swiggy Cancelled Order Refund", "Dining & Food", -460.0),
        ("Myntra Apparel Size Return Refund", "", -1499.0),
        ("IndiGo Flight Reschedule Credit Refund", "Entertainment & Travel", -3450.0),
        ("BigBasket Missing Item Refund", "Groceries", -320.0),
        ("Uber Ride Fare Adjustment Refund", "Uncategorised", -210.0),
    ]

    for year, month in months:
        last_day = calendar.monthrange(year, month)[1]
        records.extend(
            [
                {
                    "date": f"{year:04d}-{month:02d}-02",
                    "description": "NoBroker Apartment Rent UPI",
                    "category": "Housing & Rent",
                    "amount": 24000.0,
                },
                {
                    "date": f"{year:04d}-{month:02d}-05",
                    "description": "Society Maintenance Charges",
                    "category": "" if month % 4 == 0 else "Housing & Rent",
                    "amount": 3200.0,
                },
                {
                    "date": f"{year:04d}-{month:02d}-10",
                    "description": "ACT Fibernet Broadband",
                    "category": "Utilities & Bills",
                    "amount": 1179.0,
                },
                {
                    "date": f"{year:04d}-{month:02d}-15",
                    "description": "BESCOM Electricity Bill",
                    "category": "Uncategorised" if month % 3 == 0 else "Utilities & Bills",
                    "amount": float(rng.integers(1650, 2901)),
                },
                {
                    "date": f"{year:04d}-{month:02d}-18",
                    "description": "Airtel Postpaid Mobile Plan",
                    "category": "Utilities & Bills",
                    "amount": 707.0,
                },
                {
                    "date": f"{year:04d}-{month:02d}-20",
                    "description": "Netflix India Monthly Plan",
                    "category": "Entertainment & Travel",
                    "amount": 649.0,
                },
                {
                    "date": f"{year:04d}-{month:02d}-{last_day:02d}",
                    "description": (
                        "BigBasket Month-End Pantry Restock"
                        if month % 2 == 0
                        else "HPCL Petrol Pump Fuel Refill"
                    ),
                    "category": "Groceries" if month % 2 == 0 else "",
                    "amount": float(rng.integers(1450, 2951)),
                },
            ]
        )

        seasonal_boost = 1.28 if month in (3, 10, 12) else 1.0
        for _ in range(34):
            cat = str(rng.choice(variable_cats, p=cat_probs))
            merchants = MERCHANT_CATALOG[cat]
            desc, low, high = merchants[int(rng.integers(0, len(merchants)))]
            day = int(rng.integers(1, last_day + 1))
            amount = float(round((rng.integers(low, high + 1) * seasonal_boost) / 10) * 10)

            roll = float(rng.random())
            raw_cat = "" if roll < 0.04 else ("Uncategorised" if roll < 0.075 else cat)
            records.append(
                {
                    "date": f"{year:04d}-{month:02d}-{day:02d}",
                    "description": desc,
                    "category": raw_cat,
                    "amount": amount,
                }
            )

        desc, cat, amt = refund_templates[month % len(refund_templates)]
        records.append(
            {
                "date": f"{year:04d}-{month:02d}-{min(26, last_day):02d}",
                "description": desc,
                "category": cat,
                "amount": amt,
            }
        )
        if month % 2 == 1:
            desc2, cat2, amt2 = refund_templates[(month + 2) % len(refund_templates)]
            records.append(
                {
                    "date": f"{year:04d}-{month:02d}-{min(22, last_day):02d}",
                    "description": desc2,
                    "category": cat2,
                    "amount": amt2,
                }
            )

    df = pd.DataFrame(records)
    dup_indices = [12, 47, 89, 134, 178, 211, 256, 294, 330, 371, 405, 439, 468, 492]
    valid_dups = [idx for idx in dup_indices if idx < len(df)]
    df = pd.concat([df, df.iloc[valid_dups]], ignore_index=True)

    df.to_csv(RAW_CSV_PATH, index=False)
    return df


def _clean_and_reconcile_stdlib(
    raw_rows: List[Dict[str, str]],
    auto_categorise_unknowns: bool = False,
    cleaned_csv_path: Path = CLEANED_CSV_PATH,
    recon_csv_path: Path = RECON_CSV_PATH,
    report_md_path: Path = REPORT_MD_PATH,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Exact stdlib implementation producing identical outputs to the Pandas path."""
    if not raw_rows:
        raise ValueError("Input CSV contains no data rows.")
    required_cols = {"date", "description", "category", "amount"}
    missing = required_cols - set(raw_rows[0].keys())
    if missing:
        raise ValueError(f"Input CSV is missing required columns: {sorted(missing)}")

    has_tx_id = "tx_id" in raw_rows[0]
    has_payment_mode = "payment_mode" in raw_rows[0]

    parsed_rows: List[Dict[str, Any]] = []
    raw_by_month: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for row in raw_rows:
        raw_dt_str = str(row.get("date", "")).strip()
        dt = parse_single_local_timestamp(raw_dt_str)
        tx_date = dt.strftime("%Y-%m-%d")
        ym = dt.strftime("%Y-%m")
        last_day = calendar.monthrange(dt.year, dt.month)[1]
        is_month_end = dt.day == last_day
        is_boundary_ts = is_month_end or (dt.day == 1 and "00:00:00" in raw_dt_str)
        desc = str(row.get("description", "")).strip()
        amt = _round2(Decimal(str(row.get("amount", "0")).strip()))
        raw_cat = str(row.get("category", "") or "").strip()
        raw_tx_type = str(row.get("transaction_type", "") or "").strip().upper()

        item: Dict[str, Any] = {
            "tx_id": str(row.get("tx_id", "")).strip() if has_tx_id else "",
            "raw_dt_str": raw_dt_str,
            "parsed_dt": dt,
            "date": tx_date,
            "month": ym,
            "description": desc,
            "raw_category": raw_cat,
            "amount": amt,
            "raw_tx_type": raw_tx_type,
            "payment_mode": str(row.get("payment_mode", "")).strip() if has_payment_mode else "",
            "is_month_end": is_month_end,
            "is_boundary_timestamp": is_boundary_ts,
        }
        parsed_rows.append(item)
        raw_by_month[ym].append(item)

    # 1. Exact deduplication
    seen_keys = set()
    cleaned_rows: List[Dict[str, Any]] = []
    dup_rows: List[Dict[str, Any]] = []
    dup_by_month: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for item in parsed_rows:
        key = (
            (item["parsed_dt"], item["description"], item["amount"])
            if has_tx_id
            else (item["date"], item["description"], item["amount"])
        )
        if key in seen_keys:
            dup_rows.append(item)
            dup_by_month[item["month"]].append(item)
            continue
        seen_keys.add(key)

        # 2. Uncategorised normalization
        is_uncat = (item["raw_category"].lower() in UNCATEGORISED_TOKENS) or (
            item["raw_category"] not in MONTHLY_BUDGETS
        )
        category = "Uncategorised" if is_uncat else item["raw_category"]
        if is_uncat and auto_categorise_unknowns:
            category = auto_categorise(item["description"])

        # 3. Refund handling
        amt = item["amount"]
        if amt > 0 and item["raw_tx_type"] in {"REFUND", "CREDIT"}:
            amt = -amt
        is_refund = amt < 0
        tx_type = "REFUND" if is_refund else "EXPENSE"

        cleaned_rows.append(
            {
                **item,
                "category": category,
                "amount": amt,
                "transaction_type": tx_type,
                "is_refund": is_refund,
                "was_uncategorised": is_uncat,
            }
        )

    # 4. Monthly reconciliation
    clean_by_month: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in cleaned_rows:
        clean_by_month[r["month"]].append(r)

    recon_rows: List[Dict[str, Any]] = []
    max_variance = Decimal("0.00")
    max_identity_diff = Decimal("0.00")

    for ym in sorted(raw_by_month.keys()):
        r_raw = raw_by_month[ym]
        r_dup = dup_by_month.get(ym, [])
        r_cln = clean_by_month.get(ym, [])

        raw_gross = _round2(sum((x["amount"] for x in r_raw if x["amount"] > 0), Decimal("0.00")))
        raw_refunds = _round2(sum((-x["amount"] for x in r_raw if x["amount"] < 0), Decimal("0.00")))
        raw_net = _round2(sum((x["amount"] for x in r_raw), Decimal("0.00")))
        dup_net = _round2(sum((x["amount"] for x in r_dup), Decimal("0.00")))

        gross_spend = _round2(sum((x["amount"] for x in r_cln if x["amount"] > 0), Decimal("0.00")))
        refunds = _round2(sum((-x["amount"] for x in r_cln if x["amount"] < 0), Decimal("0.00")))
        refund_cnt = sum(1 for x in r_cln if x["is_refund"])
        net_spend = _round2(sum((x["amount"] for x in r_cln), Decimal("0.00")))
        uncat_cnt = sum(1 for x in r_cln if x["was_uncategorised"])
        uncat_net = _round2(sum((x["amount"] for x in r_cln if x["was_uncategorised"]), Decimal("0.00")))
        me_cnt = sum(1 for x in r_cln if x["is_month_end"])
        bt_cnt = sum(1 for x in r_cln if x["is_boundary_timestamp"])

        expected_clean_net = _round2(raw_net - dup_net)
        variance_inr = _round2(net_spend - expected_clean_net)
        ident_diff = _round2(net_spend - (gross_spend - refunds))
        max_variance = max(max_variance, abs(variance_inr))
        max_identity_diff = max(max_identity_diff, abs(ident_diff))

        budget_dec = Decimal(f"{TOTAL_MONTHLY_BUDGET_INR:.2f}")
        budget_var = _round2(net_spend - budget_dec)
        util_pct = round(float(net_spend / budget_dec) * 100.0, 1)
        budget_status = classify_budget_status(float(net_spend), TOTAL_MONTHLY_BUDGET_INR)

        recon_rows.append(
            {
                "month": ym,
                "raw_rows": len(r_raw),
                "raw_gross": float(raw_gross),
                "raw_refunds": float(raw_refunds),
                "raw_net": float(raw_net),
                "duplicates_removed": len(r_dup),
                "dup_net": float(dup_net),
                "cleaned_rows": len(r_cln),
                "gross_spend_inr": float(gross_spend),
                "refunds_inr": float(refunds),
                "refund_count": refund_cnt,
                "net_spend_inr": float(net_spend),
                "uncategorised_count": uncat_cnt,
                "uncategorised_net_inr": float(uncat_net),
                "month_end_count": me_cnt,
                "boundary_ts_count": bt_cnt,
                "expected_clean_net": float(expected_clean_net),
                "variance_inr": float(variance_inr),
                "monthly_budget_inr": TOTAL_MONTHLY_BUDGET_INR,
                "budget_variance_inr": float(budget_var),
                "utilization_pct": util_pct,
                "budget_status": budget_status,
            }
        )

    if max_variance > Decimal("0.01"):
        raise ValueError(f"Monthly reconciliation FAILED! Max variance: INR {max_variance:.2f}")
    if max_identity_diff > Decimal("0.01"):
        raise ValueError(f"Gross - Refunds != Net reconciliation FAILED! Diff: INR {max_identity_diff:.2f}")

    # Sort cleaned output chronologically descending, description ascending
    cleaned_rows.sort(key=lambda r: r["description"])
    cleaned_rows.sort(key=lambda r: r["parsed_dt"], reverse=True)

    export_cols = [
        "date",
        "description",
        "category",
        "amount",
        "transaction_type",
        "is_refund",
        "was_uncategorised",
        "is_month_end",
    ]
    if has_tx_id:
        export_cols = ["tx_id"] + export_cols
    if has_payment_mode:
        export_cols.append("payment_mode")

    with cleaned_csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=export_cols)
        writer.writeheader()
        for r in cleaned_rows:
            writer.writerow({k: (f"{r[k]:.2f}" if k == "amount" else r[k]) for k in export_cols})

    recon_cols = list(recon_rows[0].keys())
    with recon_csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=recon_cols)
        writer.writeheader()
        for r in recon_rows:
            writer.writerow(r)

    boundary_dates = sorted({r["date"] for r in cleaned_rows if r["is_month_end"]})
    dup_total = float(sum((x["amount"] for x in dup_rows), Decimal("0.00")))
    uncat_total_cnt = sum(1 for r in cleaned_rows if r["was_uncategorised"])
    refund_total_cnt = sum(1 for r in cleaned_rows if r["is_refund"])
    refund_total_val = float(sum((-r["amount"] for r in cleaned_rows if r["is_refund"]), Decimal("0.00")))

    report_lines = [
        "# RupeeLedger — Data Quality & Monthly Reconciliation Report",
        "",
        "## Executive Summary",
        f"- **Raw CSV Rows**: {len(raw_rows)}",
        f"- **Cleaned Rows Loaded**: {len(cleaned_rows)}",
        f"- **Exact Duplicates Removed**: {len(dup_rows)} (Total INR {dup_total:,.2f})",
        f"- **Uncategorised / Missing Category Rows Logged**: {uncat_total_cnt} "
        f"(Mode: {'Auto-Categorised via Keywords' if auto_categorise_unknowns else 'Normalized to Uncategorised Bucket'})",
        f"- **Refund Entries Preserved (Negative Amounts)**: {refund_total_cnt} "
        f"(Total Credits: INR {refund_total_val:,.2f})",
        f"- **Month-End Boundary Dates Verified ({len(boundary_dates)} months)**: {', '.join(boundary_dates)}",
        f"- **Max Monthly Reconciliation Variance**: INR {float(max_variance):.2f} (**PASS**)",
        "",
        "## Month-by-Month Reconciliation & Budget Breach Table",
        "| Month | Raw Rows | Dups | Cleaned | Gross Spend (INR) | Refunds (INR) | Net Spend (INR) | Uncat (Cnt / INR) | Month-End Rows | Budget (INR) | Variance (INR) | Util % | Status | Recon Diff |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |",
    ]
    for row in recon_rows:
        report_lines.append(
            f"| {row['month']} | {row['raw_rows']} | {row['duplicates_removed']} | "
            f"{row['cleaned_rows']} | {row['gross_spend_inr']:,.2f} | {row['refunds_inr']:,.2f} | "
            f"{row['net_spend_inr']:,.2f} | {row['uncategorised_count']} / {row['uncategorised_net_inr']:,.2f} | "
            f"{row['month_end_count']} | {row['monthly_budget_inr']:,.2f} | "
            f"{row['budget_variance_inr']:+,.2f} | {row['utilization_pct']:.1f}% | "
            f"{row['budget_status']} | {row['variance_inr']:.2f} |"
        )

    report_md = "\n".join(report_lines) + "\n"
    report_md_path.write_text(report_md, encoding="utf-8")
    return cleaned_rows, recon_rows, report_md


def clean_and_reconcile(
    raw_df: Any,
    auto_categorise_unknowns: bool = False,
    cleaned_csv_path: Path = CLEANED_CSV_PATH,
    recon_csv_path: Path = RECON_CSV_PATH,
    report_md_path: Path = REPORT_MD_PATH,
) -> Tuple[Any, Any, str]:
    """
    Clean edge cases, reconcile monthly totals vs raw source CSV, export outputs,
    and raise ValueError if any monthly variance exceeds INR 0.01.
    """
    if not HAS_PANDAS or isinstance(raw_df, list):
        return _clean_and_reconcile_stdlib(
            raw_df,
            auto_categorise_unknowns=auto_categorise_unknowns,
            cleaned_csv_path=cleaned_csv_path,
            recon_csv_path=recon_csv_path,
            report_md_path=report_md_path,
        )

    required_cols = {"date", "description", "category", "amount"}
    missing = required_cols - set(raw_df.columns)
    if missing:
        raise ValueError(f"Input CSV is missing required columns: {sorted(missing)}")

    df = raw_df.copy()
    raw_dt_strings = df["date"].astype(str).str.strip()
    df["parsed_dt"] = parse_local_timestamps(raw_dt_strings)
    df["tx_date"] = df["parsed_dt"].dt.strftime("%Y-%m-%d")
    df["month"] = df["parsed_dt"].dt.strftime("%Y-%m")
    df["is_month_end"] = df["parsed_dt"].dt.is_month_end
    df["is_boundary_timestamp"] = df["is_month_end"] | (
        (df["parsed_dt"].dt.day == 1) & (raw_dt_strings.str.contains("00:00:00", regex=False))
    )

    df["description"] = df["description"].fillna("").astype(str).str.strip()
    df["amount"] = pd.to_numeric(df["amount"], errors="raise").round(2)

    raw_monthly = df.groupby("month").agg(
        raw_rows=("amount", "count"),
        raw_gross=("amount", lambda s: round(float(s[s > 0].sum()), 2)),
        raw_refunds=("amount", lambda s: round(float(s[s < 0].abs().sum()), 2)),
        raw_net=("amount", lambda s: round(float(s.sum()), 2)),
    )

    dup_subset = ["parsed_dt", "description", "amount"] if "tx_id" in df.columns else ["tx_date", "description", "amount"]
    dup_mask = df.duplicated(subset=dup_subset, keep="first")
    duplicates_df = df[dup_mask].copy()
    dup_monthly = duplicates_df.groupby("month")["amount"].agg(
        duplicates_removed="count",
        dup_net=lambda s: round(float(s.sum()), 2),
    )
    cleaned = df[~dup_mask].copy()

    cleaned["raw_category"] = cleaned["category"].fillna("").astype(str).str.strip()
    uncat_mask = (
        cleaned["raw_category"].str.lower().isin(UNCATEGORISED_TOKENS)
        | (~cleaned["raw_category"].isin(MONTHLY_BUDGETS.keys()))
    )
    cleaned["was_uncategorised"] = uncat_mask
    cleaned["category"] = cleaned["raw_category"]
    cleaned.loc[uncat_mask, "category"] = "Uncategorised"

    if auto_categorise_unknowns:
        cleaned.loc[uncat_mask, "category"] = cleaned.loc[uncat_mask, "description"].apply(
            auto_categorise
        )

    raw_tx_type = (
        cleaned["transaction_type"].fillna("").astype(str).str.strip().str.upper()
        if "transaction_type" in cleaned.columns
        else pd.Series("", index=cleaned.index)
    )
    positive_refund_mask = (cleaned["amount"] > 0) & raw_tx_type.isin(["REFUND", "CREDIT"])
    if positive_refund_mask.any():
        cleaned.loc[positive_refund_mask, "amount"] = -cleaned.loc[positive_refund_mask, "amount"]

    cleaned["is_refund"] = cleaned["amount"] < 0
    cleaned["transaction_type"] = np.where(cleaned["is_refund"], "REFUND", "EXPENSE")

    clean_monthly = cleaned.groupby("month").agg(
        cleaned_rows=("amount", "count"),
        gross_spend_inr=("amount", lambda s: round(float(s[s > 0].sum()), 2)),
        refunds_inr=("amount", lambda s: round(float(s[s < 0].abs().sum()), 2)),
        refund_count=("is_refund", lambda s: int(s.sum())),
        net_spend_inr=("amount", lambda s: round(float(s.sum()), 2)),
        uncategorised_count=("was_uncategorised", lambda s: int(s.sum())),
        uncategorised_net_inr=(
            "amount",
            lambda s: round(float(s[cleaned.loc[s.index, "was_uncategorised"]].sum()), 2),
        ),
        month_end_count=("is_month_end", lambda s: int(s.sum())),
        boundary_ts_count=("is_boundary_timestamp", lambda s: int(s.sum())),
    )

    reconciliation = (
        raw_monthly.join(dup_monthly, how="left")
        .join(clean_monthly, how="left")
        .fillna({"duplicates_removed": 0, "dup_net": 0.0})
    )
    reconciliation["duplicates_removed"] = reconciliation["duplicates_removed"].astype(int)
    reconciliation["expected_clean_net"] = (
        reconciliation["raw_net"] - reconciliation["dup_net"]
    ).round(2)
    reconciliation["variance_inr"] = (
        reconciliation["net_spend_inr"] - reconciliation["expected_clean_net"]
    ).round(2)
    reconciliation["monthly_budget_inr"] = TOTAL_MONTHLY_BUDGET_INR
    reconciliation["budget_variance_inr"] = (
        reconciliation["net_spend_inr"] - reconciliation["monthly_budget_inr"]
    ).round(2)
    reconciliation["utilization_pct"] = (
        (reconciliation["net_spend_inr"] / reconciliation["monthly_budget_inr"]) * 100.0
    ).round(1)
    reconciliation["budget_status"] = reconciliation.apply(
        lambda r: classify_budget_status(float(r["net_spend_inr"]), float(r["monthly_budget_inr"])),
        axis=1,
    )

    max_variance = float(reconciliation["variance_inr"].abs().max())
    if max_variance > 0.01:
        raise ValueError(f"Monthly reconciliation FAILED! Max variance: INR {max_variance:.2f}")

    identity_diff = float(
        (
            reconciliation["net_spend_inr"]
            - (reconciliation["gross_spend_inr"] - reconciliation["refunds_inr"])
        )
        .abs()
        .max()
    )
    if identity_diff > 0.01:
        raise ValueError(f"Gross - Refunds != Net reconciliation FAILED! Diff: INR {identity_diff:.2f}")

    boundary_dates = sorted(
        cleaned.loc[cleaned["is_month_end"], "tx_date"].unique().tolist()
    )

    cleaned["date"] = cleaned["tx_date"]
    cleaned = cleaned.sort_values(by=["parsed_dt", "description"], ascending=[False, True]).reset_index(
        drop=True
    )

    export_cols = [
        "date",
        "description",
        "category",
        "amount",
        "transaction_type",
        "is_refund",
        "was_uncategorised",
        "is_month_end",
    ]
    if "tx_id" in cleaned.columns:
        export_cols = ["tx_id"] + export_cols
    if "payment_mode" in cleaned.columns:
        export_cols.append("payment_mode")

    cleaned[export_cols].to_csv(cleaned_csv_path, index=False)
    reconciliation.reset_index().to_csv(recon_csv_path, index=False)

    report_lines = [
        "# RupeeLedger — Data Quality & Monthly Reconciliation Report",
        "",
        "## Executive Summary",
        f"- **Raw CSV Rows**: {len(raw_df)}",
        f"- **Cleaned Rows Loaded**: {len(cleaned)}",
        f"- **Exact Duplicates Removed**: {len(duplicates_df)} (Total INR {duplicates_df['amount'].sum():,.2f})",
        f"- **Uncategorised / Missing Category Rows Logged**: {int(uncat_mask.sum())} "
        f"(Mode: {'Auto-Categorised via Keywords' if auto_categorise_unknowns else 'Normalized to Uncategorised Bucket'})",
        f"- **Refund Entries Preserved (Negative Amounts)**: {int(cleaned['is_refund'].sum())} "
        f"(Total Credits: INR {cleaned.loc[cleaned['is_refund'], 'amount'].abs().sum():,.2f})",
        f"- **Month-End Boundary Dates Verified ({len(boundary_dates)} months)**: {', '.join(boundary_dates)}",
        f"- **Max Monthly Reconciliation Variance**: INR {max_variance:.2f} (**PASS**)",
        "",
        "## Month-by-Month Reconciliation & Budget Breach Table",
        "| Month | Raw Rows | Dups | Cleaned | Gross Spend (INR) | Refunds (INR) | Net Spend (INR) | Uncat (Cnt / INR) | Month-End Rows | Budget (INR) | Variance (INR) | Util % | Status | Recon Diff |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |",
    ]
    for month_key, row in reconciliation.iterrows():
        report_lines.append(
            f"| {month_key} | {int(row['raw_rows'])} | {int(row['duplicates_removed'])} | "
            f"{int(row['cleaned_rows'])} | {row['gross_spend_inr']:,.2f} | {row['refunds_inr']:,.2f} | "
            f"{row['net_spend_inr']:,.2f} | {int(row['uncategorised_count'])} / {row['uncategorised_net_inr']:,.2f} | "
            f"{int(row['month_end_count'])} | {row['monthly_budget_inr']:,.2f} | "
            f"{row['budget_variance_inr']:+,.2f} | {row['utilization_pct']:.1f}% | "
            f"{row['budget_status']} | {row['variance_inr']:.2f} |"
        )

    report_md = "\n".join(report_lines) + "\n"
    report_md_path.write_text(report_md, encoding="utf-8")
    return cleaned[export_cols], reconciliation, report_md


def load_into_sqlite(cleaned_data: Any, sqlite_db_path: Path = SQLITE_DB_PATH) -> None:
    """Create SQLite database with `expenses` and `monthly_budget` tables and load data."""
    if sqlite_db_path.exists():
        sqlite_db_path.unlink()

    if isinstance(cleaned_data, list):
        expense_rows = [
            (
                str(r["date"]),
                str(r["description"]),
                str(r["category"]),
                float(r["amount"]),
                1 if bool(r["is_refund"]) else 0,
                1 if bool(r["was_uncategorised"]) else 0,
            )
            for r in cleaned_data
        ]
    else:
        expense_rows = [
            (
                str(r.date),
                str(r.description),
                str(r.category),
                float(r.amount),
                1 if bool(r.is_refund) else 0,
                1 if bool(r.was_uncategorised) else 0,
            )
            for r in cleaned_data.itertuples(index=False)
        ]

    with sqlite3.connect(sqlite_db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL,
                is_refund INTEGER NOT NULL DEFAULT 0,
                was_uncategorised INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS monthly_budget (
                category TEXT PRIMARY KEY,
                monthly_limit REAL NOT NULL
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category)")
        cursor.executemany(
            """
            INSERT INTO expenses (date, description, category, amount, is_refund, was_uncategorised)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            expense_rows,
        )
        cursor.executemany(
            "INSERT INTO monthly_budget (category, monthly_limit) VALUES (?, ?)",
            [(cat, limit) for cat, limit in MONTHLY_BUDGETS.items()],
        )
        conn.commit()


def _format_stdlib_table(rows: List[Dict[str, Any]], cols: List[str]) -> str:
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) for c in cols}
    header = "  ".join(c.rjust(widths[c]) if c != "month" else c.ljust(widths[c]) for c in cols)
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append(
            "  ".join(
                str(r[c]).ljust(widths[c]) if c in ("month", "budget_status") else str(r[c]).rjust(widths[c])
                for c in cols
            )
        )
    return "\n".join(lines)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="RupeeLedger Personal Expense ETL, Edge-Case Cleaning & Reconciliation Pipeline"
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Path to an existing input CSV (e.g., sample_expenses.csv). Omit to generate 12-month raw_expenses.csv.",
    )
    parser.add_argument(
        "--auto-categorise",
        action="store_true",
        help="Map blank/unknown categories to standardized categories via merchant keywords instead of keeping 'Uncategorised'.",
    )
    parser.add_argument(
        "--skip-sqlite",
        action="store_true",
        help="Skip rebuilding expenses.db (useful when running CSV-only reconciliation).",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)

    if args.input is not None:
        input_path = args.input if args.input.is_absolute() else (BASE_DIR / args.input)
        if not input_path.exists():
            print(f"[ERROR] Input CSV not found: {input_path}", file=sys.stderr)
            return 1
        print(f"1/3 Loading input expense CSV: {input_path.name}...")
        if HAS_PANDAS:
            raw_data: Any = pd.read_csv(input_path, keep_default_na=False)
        else:
            with input_path.open("r", newline="", encoding="utf-8") as f:
                raw_data = list(csv.DictReader(f))
        auto_cat = bool(args.auto_categorise)
    else:
        print("1/3 Generating 12-month INR raw_expenses.csv with edge cases...")
        raw_data = generate_raw_expenses()
        auto_cat = True

    print("2/3 Cleaning edge cases, handling refunds/boundaries, and reconciling monthly totals...")
    cleaned_data, reconciliation_data, _ = clean_and_reconcile(
        raw_data,
        auto_categorise_unknowns=auto_cat,
    )

    if not args.skip_sqlite:
        print("3/3 Loading cleaned data and monthly budgets into SQLite (expenses.db)...")
        load_into_sqlite(cleaned_data)
    else:
        print("3/3 Skipping SQLite load (--skip-sqlite specified).")

    print("\n=== MONTHLY RECONCILIATION SUMMARY (PASS) ===")
    display_cols = [
        "cleaned_rows",
        "gross_spend_inr",
        "refunds_inr",
        "net_spend_inr",
        "uncategorised_count",
        "month_end_count",
        "budget_variance_inr",
        "budget_status",
        "variance_inr",
    ]
    if HAS_PANDAS and not isinstance(reconciliation_data, list):
        print(reconciliation_data[display_cols].to_string())
    else:
        print(_format_stdlib_table(reconciliation_data, ["month"] + display_cols))

    print(
        f"\nDone! Exported {CLEANED_CSV_PATH.name} ({len(cleaned_data)} rows), "
        f"{RECON_CSV_PATH.name}, and {REPORT_MD_PATH.name}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
