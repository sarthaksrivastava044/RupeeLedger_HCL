# RupeeLedger — Financial Insights Summary

**Domain:** Banking & Finance (Personal Expense Governance & Retail Cash Flow)  
**Currency:** Indian Rupee (`INR ₹`)  
**Scope:**
- **Primary Warehouse Dataset (12 Monthly Cycles, `2025-12` to `2026-11`):** `524` raw rows → `14` duplicates removed → **`510` cleaned transactions** (`492` debits, `18` refunds)
- **Edge-Case Validation Dataset (`python_project/sample_expenses.csv`, `2026-01` to `2026-04`):** **`81` transactions** (`73` debits, `8` refunds, `9` uncategorised variants, `11` midnight/month-end boundary rows)

---

## 1. Key Spending Trends Across Months & Categories

### 12-Month Warehouse Trend (`2025-12` to `2026-11`)
- **Razor-Thin Annual Margin:** Annual gross outflow reached **₹10,75,511**, offset by **₹23,916** in merchant refunds, resulting in **₹10,51,595** net spend against the **₹10,56,000** annual ceiling (`₹88,000/month`) — **`99.6%` utilization** (`-₹4,405` surplus).
- **Strong Seasonal Volatility:** Monthly net spend swung by **₹33,341** (`+44.9%`) between the trough in **`2026-05` (`₹74,337`)** and the fiscal year-end peak in **`2026-03` (`₹1,07,678`)**, followed by a second festive surge in **`2026-10` (`₹97,732`)**.
- **Top-3 Category Concentration (`64.6%` of Net Outflow):**
  1. **Housing & Rent:** `₹3,26,400` (`31.0%` share, `97.1%` utilization — predictable fixed base)
  2. **Groceries:** `₹2,01,594` (`19.2%` share, `101.8%` utilization — highest frequency pressure)
  3. **Shopping:** `₹1,51,194` (`14.4%` share, `105.0%` utilization — highest annual rupee overrun at `+₹7,194`)
- **OLS Linear Regression Run-Rate:** Across 12 monthly cycles, OLS linear regression estimates a gentle downward drift of **`-₹628/month`** (`R² = 0.06` due to March/October seasonal spikes), projecting next end-of-month spend at **`₹83,172`** (`94.5%` of the ₹88,000 monthly ceiling — `NEAR_LIMIT`).

### 4-Month Edge-Case Sample Trend (`sample_expenses.csv`: `2026-01` to `2026-04`)
- **Total 4-Month Cash Flow:** Gross Spend **`₹3,63,527.00`** − Refunds **`₹11,559.00`** = Net Spend **`₹3,51,968.00`** vs. 4-Month Budget **`₹3,52,000.00`** (`-₹32.00` variance, `100.0%` utilization) — demonstrating how a household can appear "on budget" cumulatively while breaching heavily in 2 of 4 months (`2026-01` at `108.9%`, `2026-03` at `121.4%`) and recovering via disciplined dips in `2026-02` (`79.1%`) and `2026-04` (`90.6%`).

---

## 2. Impact of Refund Entries & Uncategorised Items

### A. Refund Recovery Prevents Artificial Budget Inflation
- **12-Month Warehouse:** **18 refund entries** recovered **`₹23,916`** (`2.22%` of gross spend), concentrated in **Entertainment & Travel (`₹13,800`, 57.7% of all credits)** and **Shopping (`₹6,796`, 28.4%)**. Ignoring negative refund signs would distort **Entertainment & Travel** utilization from **`104.1%` → `116.2%`** (`+12.1` percentage points) and **Shopping** from **`105.0%` → `109.7%`** (`+4.7` percentage points).
- **4-Month Sample CSV:** **8 refund entries** recovered **`₹11,559.00`** (`3.18%` of gross spend), led by **Shopping (`₹5,100.00`)**, **Entertainment & Travel (`₹3,650.00`)**, and an **uncategorised Myntra return (`-₹1,499.00`)**. In `2026-03` alone, `₹5,149.00` of refunds lowered monthly utilization from `127.2%` (gross) to `121.4%` (net).

### B. Uncategorised Spending Leakage ("Shadow Spend")
- **12-Month Warehouse:** **48 raw transactions (`9.4%` of cleaned rows)** arrived with blank or `"Uncategorised"` labels due to inconsistent UPI P2M merchant codes. Deterministic keyword rules mapped all 48 rows cleanly (logging `WAS_UNCATEGORISED = 'Y'`) so zero spend escaped category governance.
- **4-Month Sample CSV (Strict Audit Mode):** **9 rows (`11.1%` of rows)** carried dirty category tokens (`""`, `"   "`, `NULL`, `N/A`, `uncategorized`, `Unknown`), totaling **`₹16,920.00` in gross debits** and **`-₹1,499.00` in refunds** (`₹15,421.00` net, or **`4.4%` of total 4-month net outflow**). Left unbucketed or dropped, those 9 rows would understate monthly cash outflow by **`₹3,270`–`₹4,400` per month** and hide breaches!

---

## 3. Month-End Spending Spikes & Boundary Behavior

- **Recurring Month-End Pantry & Mobility Surge:** In both datasets, the final 24 hours of each calendar month consistently carry high-value replenishment transactions (BigBasket/Blinkit/Zepto month-end restocks, HPCL fuel refills, FASTag auto-topups, and airport drops):
  - **12-Month Warehouse:** All **12 of 12** calendar month-end dates (`31 Dec`, `31 Jan`, non-leap `28 Feb`, `31 Mar`, `30 Apr`, ..., `30 Nov`) contain **19 verified transactions** with `₹0.00` reconciliation variance.
  - **4-Month Sample CSV:** **8 transactions occur on month-end calendar days** (`2026-01-31`, `2026-02-28`, `2026-03-31`, `2026-04-30`), totaling **`₹23,280.00`** (`6.6%` of total 4-month spend concentrated on just 4 calendar days!), including **4 exact `23:59:59` timestamps** paired against **3 next-month `00:00:00` Spotify renewals** (`2026-02-01`, `2026-03-01`, `2026-04-01`).
- **Why Timestamp Discipline Matters:** Naive UTC offset shifting (`+05:30` IST conversion) or string-prefix date slicing would push `2026-01-31 23:59:59` (`₹1,950`) or `2026-02-28 23:59:59` (`₹1,680`) into the following month—creating artificial off-by-one-month reconciliation errors and flipping February's `79.1%` `WITHIN_BUDGET` status. Parsing wall-clock local dates via `parse_local_timestamps()` in Python and `TRUNC(TO_TIMESTAMP(...))` in Oracle keeps **100% of boundary rows** in their exact accounting month.

---

## 4. Budget Breach Highlights (PL/SQL & Python Verification)

| Scope | Breached Units | Highest Overrun Driver | Chronic Breach Frequency |
| :--- | :--- | :--- | :--- |
| **12-Month Warehouse (`96` category-months)** | **32 `BREACHED`**, 36 `NEAR_LIMIT`, 28 `WITHIN_BUDGET`; **4 aggregate months** (`2026-01`, `2026-03`, `2026-04`, `2026-10`) | `2026-03` Entertainment & Travel (**`+₹18,399`**, `293.7%`) and `2026-10` Shopping (**`+₹18,080`**, `250.7%`) | **Groceries (`7/12` months)** & **Transport & Fuel (`6/12` months)** |
| **4-Month Sample CSV (`32` category-months)** | **11 `BREACHED`**, 14 `NEAR_LIMIT`, 7 `WITHIN_BUDGET`; **2 aggregate months** (`2026-01`: `+₹7,795`, `2026-03`: `+₹18,795`) | `2026-03` Entertainment & Travel (**`+₹8,618`**, `190.7%`) and `2026-03` Shopping (**`+₹6,300`**, `152.5%`) | **Groceries, Shopping, Utilities & Travel (`2/4` months each)** |

---

## 5. Actionable Personal Finance Recommendations

1. **Rebalance Essential Ceilings Using the Housing Buffer (Zero Total Budget Increase):** Housing & Rent consistently finishes under budget by `₹800/month` (`-₹9,600/year`, `97.1%` utilization). Re-allocating **`+₹500/month` to Groceries (`₹16,500 → ₹17,000`)** and **`+₹300/month` to Transport & Fuel (`₹7,200 → ₹7,500`)** immediately eliminates recurring essential-need alert fatigue while holding the total household cap fixed at `₹88,000/month`.
2. **Create a Seasonal Sinking Fund for March & October Peaks:** Setting aside **`₹3,500/month`** in non-peak months (`May–Sep`, `Feb`) builds a `₹21,000` seasonal buffer that absorbs fiscal year-end travel (`March`) and festive shopping (`October`) surges without breaching the ₹88,000 monthly envelope.
3. **Cap Uncategorised UPI Leakage Weekly:** Any month with `> ₹2,500` in `'Uncategorised'` spend (observed in all 4 sample months: `₹3,270`–`₹4,400`) should trigger a weekly merchant-tagging review so discretionary cashless UPI payments cannot bypass Shopping or Dining caps.
4. **Track Gross vs. Net Spend on High-Return Categories:** Maintain separate Gross Spend and Refund KPIs for **Shopping** and **Entertainment & Travel** so pending e-commerce/airline returns do not trigger premature budget freezes—while auditing refund settlement delays beyond 7 business days.
5. **Enforce a 25th-of-Month Pre-Close Check:** Because **6.6%** of monthly outflow clusters on the final calendar day (`28/30/31st`), running `sp_check_monthly_budget` on the **25th** catches `NEAR_LIMIT` (`80%–100%`) categories 5–6 days before month-end restocks push them into `BREACHED`.
