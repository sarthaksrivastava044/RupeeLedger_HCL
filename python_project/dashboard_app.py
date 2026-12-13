"""
Personal Expense Tracker & Budget Dashboard — Interactive Dash + Plotly Web App
Reads live data from SQLite (`expenses.db`) and writes new expenses directly to SQLite.

Run:
    python expense_pipeline.py   # First time only to generate & load expenses.db
    python dashboard_app.py
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Tuple

import dash
import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Input, Output, State, dcc, html

DB_PATH = Path(__file__).resolve().parent / "expenses.db"

DARK_BG = "#0B1120"
CARD_BG = "#111827"
BORDER_COLOR = "#1F2937"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
ACCENT_EMERALD = "#10B981"
ACCENT_BLUE = "#38BDF8"
ACCENT_AMBER = "#F59E0B"
ACCENT_CRIMSON = "#EF4444"

CATEGORY_COLORS = [
    "#38BDF8",
    "#10B981",
    "#F59E0B",
    "#A78BFA",
    "#FB7185",
    "#2DD4BF",
    "#F97316",
    "#818CF8",
]


def format_inr(value: float) -> str:
    """Format numeric value using Indian Rupee numbering (e.g., ₹1,24,500)."""
    sign = "-" if value < 0 else ""
    whole = int(round(abs(value)))
    s = str(whole)
    if len(s) <= 3:
        return f"{sign}₹{s}"
    last_three = s[-3:]
    rest = s[:-3]
    parts = []
    while len(rest) > 2:
        parts.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        parts.insert(0, rest)
    return f"{sign}₹{','.join(parts)},{last_three}"


def fetch_data() -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Read live `expenses` and `monthly_budget` tables from SQLite."""
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"SQLite database not found at {DB_PATH}. Run `python expense_pipeline.py` first."
        )
    with sqlite3.connect(DB_PATH) as conn:
        expenses_df = pd.read_sql_query(
            "SELECT id, date, description, category, amount, is_refund FROM expenses ORDER BY date DESC, id DESC",
            conn,
        )
        budget_df = pd.read_sql_query(
            "SELECT category, monthly_limit FROM monthly_budget ORDER BY category",
            conn,
        )
    expenses_df["month"] = expenses_df["date"].astype(str).str.slice(0, 7)
    return expenses_df, budget_df


def insert_expense(tx_date: str, description: str, category: str, amount: float) -> None:
    """Persist a new transaction directly into SQLite `expenses` table."""
    is_refund = 1 if amount < 0 else 0
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO expenses (date, description, category, amount, is_refund, was_uncategorised)
            VALUES (?, ?, ?, ?, ?, 0)
            """,
            (tx_date, description.strip(), category, round(amount, 2), is_refund),
        )
        conn.commit()


def build_kpi_card(title: str, value: str, subtitle: str, accent: str) -> dbc.Col:
    return dbc.Col(
        dbc.Card(
            dbc.CardBody(
                [
                    html.Div(
                        title,
                        style={
                            "fontSize": "12px",
                            "color": TEXT_MUTED,
                            "fontWeight": "500",
                            "marginBottom": "8px",
                        },
                    ),
                    html.Div(
                        value,
                        style={
                            "fontSize": "26px",
                            "fontWeight": "700",
                            "color": accent,
                            "fontFamily": "JetBrains Mono, monospace",
                        },
                    ),
                    html.Div(
                        subtitle,
                        style={
                            "fontSize": "12px",
                            "color": TEXT_MUTED,
                            "marginTop": "6px",
                        },
                    ),
                ]
            ),
            style={
                "backgroundColor": CARD_BG,
                "border": f"1px solid {BORDER_COLOR}",
                "borderRadius": "10px",
                "height": "100%",
            },
        ),
        xs=12,
        sm=6,
        lg=3,
        className="mb-3",
    )


app = dash.Dash(
    __name__,
    external_stylesheets=[dbc.themes.CYBORG],
    meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}],
)
app.title = "Personal Expense Tracker & Budget Dashboard"


def get_initial_options() -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    if not DB_PATH.exists():
        return ([{"label": "All 12 Months", "value": "ALL"}], [{"label": "All Categories", "value": "ALL"}])
    exp_df, bud_df = fetch_data()
    months = sorted(exp_df["month"].dropna().unique().tolist())
    categories = sorted(bud_df["category"].dropna().unique().tolist())
    month_opts = [{"label": "All 12 Months", "value": "ALL"}] + [
        {"label": m, "value": m} for m in months
    ]
    cat_opts = [{"label": "All Categories", "value": "ALL"}] + [
        {"label": c, "value": c} for c in categories
    ]
    return month_opts, cat_opts


MONTH_OPTIONS, CATEGORY_OPTIONS = get_initial_options()
FORM_CATEGORY_OPTIONS = [opt for opt in CATEGORY_OPTIONS if opt["value"] != "ALL"]

app.layout = dbc.Container(
    fluid=True,
    style={"backgroundColor": DARK_BG, "minHeight": "100vh", "color": TEXT_PRIMARY, "padding": "24px"},
    children=[
        dcc.Store(id="refresh-trigger", data=0),
        # Header
        dbc.Row(
            [
                dbc.Col(
                    [
                        html.H2(
                            "Personal Expense Tracker & Budget Dashboard",
                            style={"fontWeight": "700", "marginBottom": "4px", "color": TEXT_PRIMARY},
                        ),
                        html.P(
                            "Live SQLite-backed INR financial ledger with budget breach monitoring",
                            style={"color": TEXT_MUTED, "marginBottom": "0", "fontSize": "14px"},
                        ),
                    ],
                    md=8,
                ),
                dbc.Col(
                    dbc.Row(
                        [
                            dbc.Col(
                                [
                                    html.Label("Month Slicer", style={"fontSize": "12px", "color": TEXT_MUTED}),
                                    dcc.Dropdown(
                                        id="month-filter",
                                        options=MONTH_OPTIONS,
                                        value="ALL",
                                        clearable=False,
                                        style={"color": "#0F172A"},
                                    ),
                                ],
                                xs=6,
                            ),
                            dbc.Col(
                                [
                                    html.Label("Category Slicer", style={"fontSize": "12px", "color": TEXT_MUTED}),
                                    dcc.Dropdown(
                                        id="category-filter",
                                        options=CATEGORY_OPTIONS,
                                        value="ALL",
                                        clearable=False,
                                        style={"color": "#0F172A"},
                                    ),
                                ],
                                xs=6,
                            ),
                        ],
                        className="g-2",
                    ),
                    md=4,
                ),
            ],
            className="align-items-center mb-4 pb-3",
            style={"borderBottom": f"1px solid {BORDER_COLOR}"},
        ),
        # KPI Cards Row
        dbc.Row(id="kpi-row", className="g-3 mb-2"),
        # Add New Expense Form
        dbc.Card(
            dbc.CardBody(
                [
                    html.H5(
                        "Add New Expense or Refund (Saves Directly to SQLite)",
                        style={"fontWeight": "600", "fontSize": "15px", "marginBottom": "14px"},
                    ),
                    dbc.Row(
                        [
                            dbc.Col(
                                [
                                    html.Label("Date", style={"fontSize": "12px", "color": TEXT_MUTED}),
                                    dbc.Input(
                                        id="input-date",
                                        type="date",
                                        value=date.today().isoformat(),
                                        style={"backgroundColor": DARK_BG, "color": TEXT_PRIMARY, "borderColor": BORDER_COLOR},
                                    ),
                                ],
                                xs=12,
                                md=2,
                            ),
                            dbc.Col(
                                [
                                    html.Label("Description", style={"fontSize": "12px", "color": TEXT_MUTED}),
                                    dbc.Input(
                                        id="input-desc",
                                        type="text",
                                        placeholder="e.g., Swiggy Dinner or Amazon Refund",
                                        style={"backgroundColor": DARK_BG, "color": TEXT_PRIMARY, "borderColor": BORDER_COLOR},
                                    ),
                                ],
                                xs=12,
                                md=4,
                            ),
                            dbc.Col(
                                [
                                    html.Label("Category", style={"fontSize": "12px", "color": TEXT_MUTED}),
                                    dcc.Dropdown(
                                        id="input-category",
                                        options=FORM_CATEGORY_OPTIONS,
                                        value=FORM_CATEGORY_OPTIONS[0]["value"] if FORM_CATEGORY_OPTIONS else "Dining & Food",
                                        clearable=False,
                                        style={"color": "#0F172A"},
                                    ),
                                ],
                                xs=12,
                                md=3,
                            ),
                            dbc.Col(
                                [
                                    html.Label("Amount (INR, negative = refund)", style={"fontSize": "12px", "color": TEXT_MUTED}),
                                    dbc.Input(
                                        id="input-amount",
                                        type="number",
                                        placeholder="1250",
                                        step="0.01",
                                        style={"backgroundColor": DARK_BG, "color": TEXT_PRIMARY, "borderColor": BORDER_COLOR},
                                    ),
                                ],
                                xs=8,
                                md=2,
                            ),
                            dbc.Col(
                                [
                                    html.Label("\u00a0", style={"fontSize": "12px", "display": "block"}),
                                    dbc.Button(
                                        "Save Expense",
                                        id="submit-expense-btn",
                                        color="success",
                                        className="w-100",
                                        style={"fontWeight": "600"},
                                    ),
                                ],
                                xs=4,
                                md=1,
                            ),
                        ],
                        className="g-2 align-items-end",
                    ),
                    html.Div(id="form-feedback", className="mt-2", style={"fontSize": "13px"}),
                ]
            ),
            style={"backgroundColor": CARD_BG, "border": f"1px solid {BORDER_COLOR}", "borderRadius": "10px"},
            className="mb-4",
        ),
        # Charts Row 1: Monthly Trend + Category Donut
        dbc.Row(
            [
                dbc.Col(
                    dbc.Card(
                        dbc.CardBody(dcc.Graph(id="monthly-trend-chart", config={"displayModeBar": False})),
                        style={"backgroundColor": CARD_BG, "border": f"1px solid {BORDER_COLOR}", "borderRadius": "10px"},
                    ),
                    xs=12,
                    lg=7,
                    className="mb-4",
                ),
                dbc.Col(
                    dbc.Card(
                        dbc.CardBody(dcc.Graph(id="category-donut-chart", config={"displayModeBar": False})),
                        style={"backgroundColor": CARD_BG, "border": f"1px solid {BORDER_COLOR}", "borderRadius": "10px"},
                    ),
                    xs=12,
                    lg=5,
                    className="mb-4",
                ),
            ],
            className="g-3",
        ),
        # Charts Row 2: Budget vs Actual Bar Chart
        dbc.Row(
            dbc.Col(
                dbc.Card(
                    dbc.CardBody(dcc.Graph(id="budget-vs-actual-chart", config={"displayModeBar": False})),
                    style={"backgroundColor": CARD_BG, "border": f"1px solid {BORDER_COLOR}", "borderRadius": "10px"},
                ),
                xs=12,
                className="mb-4",
            )
        ),
    ],
)


@app.callback(
    Output("refresh-trigger", "data"),
    Output("form-feedback", "children"),
    Output("input-desc", "value"),
    Output("input-amount", "value"),
    Input("submit-expense-btn", "n_clicks"),
    State("input-date", "value"),
    State("input-desc", "value"),
    State("input-category", "value"),
    State("input-amount", "value"),
    State("refresh-trigger", "data"),
    prevent_initial_call=True,
)
def handle_add_expense(
    n_clicks: int,
    tx_date: str,
    description: str,
    category: str,
    amount: Any,
    current_trigger: int,
):
    if not n_clicks:
        return dash.no_update, "", dash.no_update, dash.no_update

    if not tx_date or not description or not str(description).strip():
        return dash.no_update, html.Span("Please enter a valid date and description.", style={"color": ACCENT_CRIMSON}), dash.no_update, dash.no_update

    try:
        numeric_amount = float(amount)
        if numeric_amount == 0:
            raise ValueError("Amount cannot be zero.")
    except (TypeError, ValueError):
        return dash.no_update, html.Span("Please enter a non-zero numeric INR amount.", style={"color": ACCENT_CRIMSON}), dash.no_update, dash.no_update

    insert_expense(tx_date, str(description), str(category), numeric_amount)
    kind = "Refund" if numeric_amount < 0 else "Expense"
    return (
        (current_trigger or 0) + 1,
        html.Span(
            f"{kind} saved to expenses.db: {description.strip()} ({format_inr(numeric_amount)})",
            style={"color": ACCENT_EMERALD},
        ),
        "",
        None,
    )


@app.callback(
    Output("month-filter", "options"),
    Output("kpi-row", "children"),
    Output("category-donut-chart", "figure"),
    Output("monthly-trend-chart", "figure"),
    Output("budget-vs-actual-chart", "figure"),
    Input("month-filter", "value"),
    Input("category-filter", "value"),
    Input("refresh-trigger", "data"),
)
def update_dashboard(selected_month: str, selected_category: str, _trigger: int):
    expenses_df, budget_df = fetch_data()
    all_months = sorted(expenses_df["month"].dropna().unique().tolist())
    month_opts = [{"label": "All 12 Months", "value": "ALL"}] + [
        {"label": m, "value": m} for m in all_months
    ]

    filtered = expenses_df.copy()
    if selected_month and selected_month != "ALL":
        filtered = filtered[filtered["month"] == selected_month]
    if selected_category and selected_category != "ALL":
        filtered = filtered[filtered["category"] == selected_category]

    total_spend = float(filtered.loc[filtered["amount"] > 0, "amount"].sum())
    total_refunds = float(filtered.loc[filtered["amount"] < 0, "amount"].abs().sum())
    net_spend = total_spend - total_refunds

    # Calculate exact category-month budget breach count
    budget_map = dict(zip(budget_df["category"], budget_df["monthly_limit"]))
    if not filtered.empty:
        mc_net = filtered.groupby(["month", "category"])["amount"].sum().reset_index()
        mc_net["limit"] = mc_net["category"].map(budget_map).fillna(0.0)
        breach_count = int((mc_net["amount"] > mc_net["limit"]).sum())
    else:
        breach_count = 0

    kpi_cards = [
        build_kpi_card("Total Spend", format_inr(total_spend), f"{int((filtered['amount'] > 0).sum())} debit entries", TEXT_PRIMARY),
        build_kpi_card("Net Spend (After Refunds)", format_inr(net_spend), "Algebraic net outflow", ACCENT_BLUE),
        build_kpi_card("Total Refunds", format_inr(total_refunds), f"{int((filtered['amount'] < 0).sum())} credit adjustments", ACCENT_EMERALD),
        build_kpi_card(
            "Budget Breach Count",
            str(breach_count),
            "Category-months over limit",
            ACCENT_CRIMSON if breach_count > 0 else ACCENT_EMERALD,
        ),
    ]

    base_layout = dict(
        paper_bgcolor=CARD_BG,
        plot_bgcolor=CARD_BG,
        font=dict(color=TEXT_PRIMARY, family="DM Sans, sans-serif"),
        margin=dict(l=40, r=20, t=50, b=40),
    )

    # 1. Category Breakdown Donut Chart
    cat_agg = (
        filtered.groupby("category", as_index=False)["amount"]
        .sum()
        .assign(net=lambda d: d["amount"].clip(lower=0))
    )
    donut_fig = px.pie(
        cat_agg,
        names="category",
        values="net",
        hole=0.58,
        title="Category Spend Breakdown (Net INR)",
        color_discrete_sequence=CATEGORY_COLORS,
    )
    donut_fig.update_traces(textposition="inside", textinfo="percent", hovertemplate="%{label}<br>₹%{value:,.0f} (%{percent})<extra></extra>")
    donut_fig.update_layout(**base_layout, legend=dict(orientation="h", y=-0.2))

    # 2. Monthly Spend Trend Line Chart
    trend_source = expenses_df.copy()
    if selected_category and selected_category != "ALL":
        trend_source = trend_source[trend_source["category"] == selected_category]
        target_budget = float(budget_map.get(selected_category, 0.0))
    else:
        target_budget = float(budget_df["monthly_limit"].sum())

    monthly_df = (
        trend_source.groupby("month")
        .agg(
            gross_spend=("amount", lambda s: s[s > 0].sum()),
            net_spend=("amount", "sum"),
        )
        .reset_index()
        .sort_values("month")
    )
    trend_fig = go.Figure()
    trend_fig.add_trace(
        go.Scatter(
            x=monthly_df["month"],
            y=monthly_df["gross_spend"],
            mode="lines+markers",
            name="Gross Spend",
            line=dict(color=ACCENT_AMBER, width=2, dash="dot"),
        )
    )
    trend_fig.add_trace(
        go.Scatter(
            x=monthly_df["month"],
            y=monthly_df["net_spend"],
            mode="lines+markers",
            name="Net Spend",
            line=dict(color=ACCENT_BLUE, width=3),
            fill="tozeroy",
            fillcolor="rgba(56, 189, 248, 0.12)",
        )
    )
    trend_fig.add_hline(
        y=target_budget,
        line_dash="dash",
        line_color=ACCENT_CRIMSON,
        annotation_text=f"Monthly Budget ({format_inr(target_budget)})",
        annotation_font_color=ACCENT_CRIMSON,
    )
    trend_fig.update_layout(
        **base_layout,
        title="Monthly Spend Trend (Gross vs. Net INR)",
        xaxis=dict(gridcolor=BORDER_COLOR, title="Month"),
        yaxis=dict(gridcolor=BORDER_COLOR, title="INR (₹)"),
        legend=dict(orientation="h", y=1.12, x=0),
    )

    # 3. Budget vs Actual Bar Chart
    months_multiplier = len(all_months) if selected_month == "ALL" else 1
    bva_df = budget_df.copy()
    if selected_category and selected_category != "ALL":
        bva_df = bva_df[bva_df["category"] == selected_category]
    bva_df["budget_allocated"] = bva_df["monthly_limit"] * months_multiplier
    actual_by_cat = filtered.groupby("category")["amount"].sum().to_dict()
    bva_df["actual_net"] = bva_df["category"].map(actual_by_cat).fillna(0.0)
    bva_df["bar_color"] = [
        ACCENT_CRIMSON if act > bud else ACCENT_EMERALD
        for act, bud in zip(bva_df["actual_net"], bva_df["budget_allocated"])
    ]

    bva_fig = go.Figure()
    bva_fig.add_trace(
        go.Bar(
            x=bva_df["category"],
            y=bva_df["budget_allocated"],
            name="Budget Allocated",
            marker_color="#334155",
        )
    )
    bva_fig.add_trace(
        go.Bar(
            x=bva_df["category"],
            y=bva_df["actual_net"],
            name="Actual Net Spend",
            marker_color=bva_df["bar_color"],
        )
    )
    bva_fig.update_layout(
        **base_layout,
        title="Budget vs. Actual Spend by Category (Crimson = Breach)",
        barmode="group",
        xaxis=dict(gridcolor=BORDER_COLOR),
        yaxis=dict(gridcolor=BORDER_COLOR, title="INR (₹)"),
        legend=dict(orientation="h", y=1.12, x=0),
    )

    return month_opts, kpi_cards, donut_fig, trend_fig, bva_fig


if __name__ == "__main__":
    app.run(debug=True)
