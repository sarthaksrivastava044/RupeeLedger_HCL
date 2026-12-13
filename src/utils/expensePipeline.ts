export const EXPENSE_CATEGORIES = [
  'Housing & Rent',
  'Groceries',
  'Dining & Food',
  'Utilities & Bills',
  'Transport & Fuel',
  'Shopping',
  'Healthcare',
  'Entertainment & Travel',
] as const;

export type ExpenseCategory = (typeof EXPENSE_CATEGORIES)[number];

export interface RawExpenseRow {
  rowId: number;
  txDate: string; // YYYY-MM-DD
  description: string;
  category: string; // May be blank or "Uncategorised"
  amount: number; // Positive outflow or negative refund (INR)
}

export interface ExpenseRecord {
  id: number;
  txDate: string;
  description: string;
  category: ExpenseCategory;
  amount: number;
  isRefund: boolean;
  wasUncategorised: boolean;
  source: 'seed' | 'manual';
}

export interface MonthlyBudgetRecord {
  category: ExpenseCategory;
  monthlyLimit: number;
}

export interface MonthlyReconciliationRow {
  month: string;
  rawRowCount: number;
  cleanedRowCount: number;
  duplicatesRemoved: number;
  rawNetTotal: number;
  duplicateNetValue: number;
  cleanedNetTotal: number;
  variance: number;
  hasMonthEndBoundary: boolean;
}

export interface PipelineAuditResult {
  rawRows: RawExpenseRow[];
  cleanedRows: ExpenseRecord[];
  rawRowCount: number;
  cleanedRowCount: number;
  duplicatesRemoved: number;
  duplicateNetValue: number;
  autoCategorisedCount: number;
  autoCategorisedSamples: Array<{
    txDate: string;
    description: string;
    originalCategory: string;
    assignedCategory: ExpenseCategory;
    amount: number;
  }>;
  refundCount: number;
  totalRefundValue: number;
  monthEndBoundaryDates: string[];
  monthlyReconciliation: MonthlyReconciliationRow[];
  totalVariance: number;
}

export const DEFAULT_MONTHLY_BUDGETS: MonthlyBudgetRecord[] = [
  { category: 'Housing & Rent', monthlyLimit: 28000 },
  { category: 'Groceries', monthlyLimit: 16500 },
  { category: 'Dining & Food', monthlyLimit: 6500 },
  { category: 'Utilities & Bills', monthlyLimit: 4500 },
  { category: 'Transport & Fuel', monthlyLimit: 7200 },
  { category: 'Shopping', monthlyLimit: 12000 },
  { category: 'Healthcare', monthlyLimit: 3800 },
  { category: 'Entertainment & Travel', monthlyLimit: 9500 },
];

export const CATEGORY_KEYWORDS: Record<ExpenseCategory, string[]> = {
  'Housing & Rent': ['rent', 'hra', 'nobroker', 'society', 'maintenance', 'urban company', 'plumber', 'househelp'],
  Groceries: ['bigbasket', 'blinkit', 'zepto', 'dmart', 'reliance fresh', 'nature basket', 'milk', 'grocery', 'supermarket', 'organic'],
  'Dining & Food': ['swiggy', 'zomato', 'starbucks', 'blue tokai', 'third wave', 'cafe', 'restaurant', 'biryani', 'bakery', 'chai', 'food'],
  'Utilities & Bills': ['bescom', 'tata power', 'act fibernet', 'jiofiber', 'airtel', 'electricity', 'broadband', 'gas', 'indane', 'water bill', 'postpaid'],
  'Transport & Fuel': ['uber', 'ola', 'rapido', 'metro', 'bmrc', 'dmrc', 'hpcl', 'indianoil', 'bpcl', 'petrol', 'fastag', 'parking', 'auto'],
  Shopping: ['amazon', 'flipkart', 'myntra', 'croma', 'decathlon', 'nykaa', 'zara', 'uniqlo', 'ikea', 'electronics'],
  Healthcare: ['apollo', '1mg', 'pharmeasy', 'practo', 'cult.fit', 'diagnostic', 'pharmacy', 'dental', 'clinic', 'hospital'],
  'Entertainment & Travel': ['bookmyshow', 'pvr', 'netflix', 'spotify', 'prime video', 'indigo', 'air india', 'makemytrip', 'irctc', 'hotel', 'flight'],
};

export function categoriseDescription(description: string): ExpenseCategory {
  const normalized = description.trim().toLowerCase();
  for (const category of EXPENSE_CATEGORIES) {
    const keywords = CATEGORY_KEYWORDS[category];
    if (keywords.some((kw) => normalized.includes(kw))) {
      return category;
    }
  }
  return 'Shopping';
}

export function isValidCategory(value: string): value is ExpenseCategory {
  return (EXPENSE_CATEGORIES as readonly string[]).includes(value);
}

// Deterministic Mulberry32 PRNG for reproducible 12-month INR dataset
function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const MONTHS_12: Array<{ year: number; month: number; days: number }> = [
  { year: 2025, month: 12, days: 31 },
  { year: 2026, month: 1, days: 31 },
  { year: 2026, month: 2, days: 28 },
  { year: 2026, month: 3, days: 31 },
  { year: 2026, month: 4, days: 30 },
  { year: 2026, month: 5, days: 31 },
  { year: 2026, month: 6, days: 30 },
  { year: 2026, month: 7, days: 31 },
  { year: 2026, month: 8, days: 31 },
  { year: 2026, month: 9, days: 30 },
  { year: 2026, month: 10, days: 31 },
  { year: 2026, month: 11, days: 30 },
];

const MERCHANTS_BY_CATEGORY: Record<
  ExpenseCategory,
  Array<{ desc: string; min: number; max: number }>
> = {
  'Housing & Rent': [
    { desc: 'NoBroker Apartment Rent UPI', min: 24000, max: 24000 },
    { desc: 'Society Maintenance Charges', min: 2800, max: 3500 },
    { desc: 'Urban Company Home Deep Cleaning', min: 1400, max: 2900 },
  ],
  Groceries: [
    { desc: 'BigBasket Weekly Groceries', min: 1450, max: 3400 },
    { desc: 'Blinkit Fresh Produce & Milk', min: 480, max: 1350 },
    { desc: 'Zepto Instant Grocery Order', min: 390, max: 1180 },
    { desc: 'DMart Monthly Pantry Restock', min: 2200, max: 4600 },
  ],
  'Dining & Food': [
    { desc: 'Swiggy Dinner Delivery', min: 380, max: 1250 },
    { desc: 'Zomato Weekend Order', min: 450, max: 1480 },
    { desc: 'Blue Tokai Coffee Roasters', min: 320, max: 780 },
    { desc: 'Third Wave Coffee & Bakery', min: 340, max: 850 },
    { desc: 'South Indian Filter Cafe', min: 260, max: 690 },
  ],
  'Utilities & Bills': [
    { desc: 'BESCOM Electricity Bill', min: 1450, max: 2950 },
    { desc: 'ACT Fibernet Broadband', min: 1179, max: 1179 },
    { desc: 'Airtel Postpaid Mobile Plan', min: 707, max: 825 },
    { desc: 'Indane Piped Gas Bill', min: 650, max: 1150 },
  ],
  'Transport & Fuel': [
    { desc: 'Uber India Airport & City Rides', min: 240, max: 1150 },
    { desc: 'HPCL Petrol Pump Fuel', min: 1200, max: 2650 },
    { desc: 'Metro Rail Smart Card Recharge', min: 500, max: 1000 },
    { desc: 'FASTag Highway Toll Recharge', min: 400, max: 950 },
  ],
  Shopping: [
    { desc: 'Amazon India Household & Tech', min: 899, max: 5499 },
    { desc: 'Flipkart Electronics Accessory', min: 749, max: 4299 },
    { desc: 'Myntra Apparel Order', min: 1199, max: 3899 },
    { desc: 'Decathlon Sports Gear', min: 999, max: 3200 },
  ],
  Healthcare: [
    { desc: 'Apollo Pharmacy Prescription', min: 420, max: 1850 },
    { desc: '1mg Lab Diagnostic Test', min: 899, max: 2450 },
    { desc: 'Cult.fit Wellness Membership', min: 1499, max: 1999 },
    { desc: 'Practo Dental & Clinic Visit', min: 750, max: 2200 },
  ],
  'Entertainment & Travel': [
    { desc: 'BookMyShow PVR IMAX Tickets', min: 650, max: 1650 },
    { desc: 'Netflix India Monthly Plan', min: 649, max: 649 },
    { desc: 'IndiGo Domestic Flight Booking', min: 3800, max: 7600 },
    { desc: 'MakeMyTrip Weekend Hotel Stay', min: 2900, max: 6800 },
    { desc: 'Spotify Premium Individual', min: 119, max: 119 },
  ],
};

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

function formatDate(year: number, month: number, day: number): string {
  return `${year}-${pad2(month)}-${pad2(day)}`;
}

export function generateRawExpensesDataset(seed = 202604): RawExpenseRow[] {
  const rand = mulberry32(seed);
  const rows: RawExpenseRow[] = [];
  let rowId = 1;

  const pickInt = (min: number, max: number) =>
    Math.floor(rand() * (max - min + 1)) + min;

  for (const m of MONTHS_12) {
    // 1. Fixed monthly anchors (Rent on 2nd, Broadband on 10th, Electricity on 15th, Netflix on 20th)
    rows.push({
      rowId: rowId++,
      txDate: formatDate(m.year, m.month, 2),
      description: 'NoBroker Apartment Rent UPI',
      category: 'Housing & Rent',
      amount: 24000,
    });
    rows.push({
      rowId: rowId++,
      txDate: formatDate(m.year, m.month, 5),
      description: 'Society Maintenance Charges',
      category: m.month % 4 === 0 ? '' : 'Housing & Rent', // deliberate blank edge case
      amount: 3200,
    });
    rows.push({
      rowId: rowId++,
      txDate: formatDate(m.year, m.month, 10),
      description: 'ACT Fibernet Broadband',
      category: 'Utilities & Bills',
      amount: 1179,
    });
    rows.push({
      rowId: rowId++,
      txDate: formatDate(m.year, m.month, 15),
      description: 'BESCOM Electricity Bill',
      category: m.month % 3 === 0 ? 'Uncategorised' : 'Utilities & Bills',
      amount: pickInt(1650, 2900),
    });
    rows.push({
      rowId: rowId++,
      txDate: formatDate(m.year, m.month, 18),
      description: 'Airtel Postpaid Mobile Plan',
      category: 'Utilities & Bills',
      amount: 707,
    });
    rows.push({
      rowId: rowId++,
      txDate: formatDate(m.year, m.month, 20),
      description: 'Netflix India Monthly Plan',
      category: 'Entertainment & Travel',
      amount: 649,
    });

    // 2. Deliberate month-end boundary transaction on exact last day (31 Jan, 28 Feb, 31 Mar, etc.)
    rows.push({
      rowId: rowId++,
      txDate: formatDate(m.year, m.month, m.days),
      description:
        m.month % 2 === 0
          ? 'BigBasket Month-End Pantry Restock'
          : 'HPCL Petrol Pump Fuel Refill',
      category: m.month % 2 === 0 ? 'Groceries' : '',
      amount: pickInt(1450, 2950),
    });

    // 3. Variable daily transactions (~34 per month => ~495 unique rows across 12 months)
    const variableCategories: ExpenseCategory[] = [
      'Groceries',
      'Dining & Food',
      'Transport & Fuel',
      'Shopping',
      'Healthcare',
      'Entertainment & Travel',
    ];

    const weights = [0.24, 0.28, 0.17, 0.14, 0.08, 0.09];
    const txCount = 34;

    for (let i = 0; i < txCount; i++) {
      const r = rand();
      let acc = 0;
      let cat: ExpenseCategory = 'Dining & Food';
      for (let cIdx = 0; cIdx < variableCategories.length; cIdx++) {
        acc += weights[cIdx];
        if (r <= acc) {
          cat = variableCategories[cIdx];
          break;
        }
      }

      const pool = MERCHANTS_BY_CATEGORY[cat];
      const merchant = pool[Math.floor(rand() * pool.length)];
      const day = pickInt(1, m.days);

      // Slight seasonal spend surge in Oct (festive Diwali) & Mar (year-end travel) to create realistic budget breaches
      const seasonalBoost = m.month === 10 || m.month === 3 || m.month === 12 ? 1.28 : 1.0;
      const amount = Math.round((pickInt(merchant.min, merchant.max) * seasonalBoost) / 10) * 10;

      // Deliberately inject ~7% uncategorised/blank categories
      let rawCategory: string = cat;
      const edgeRoll = rand();
      if (edgeRoll < 0.04) {
        rawCategory = '';
      } else if (edgeRoll < 0.075) {
        rawCategory = 'Uncategorised';
      }

      rows.push({
        rowId: rowId++,
        txDate: formatDate(m.year, m.month, day),
        description: merchant.desc,
        category: rawCategory,
        amount,
      });
    }

    // 4. Deliberate negative refund entries (1–2 per month)
    const refundPool: Array<{ desc: string; cat: string; amt: number }> = [
      { desc: 'Amazon India Order Return Refund', cat: 'Shopping', amt: -1899 },
      { desc: 'Swiggy Cancelled Order Refund', cat: 'Dining & Food', amt: -460 },
      { desc: 'Myntra Apparel Size Return Refund', cat: '', amt: -1499 },
      { desc: 'IndiGo Flight Reschedule Credit Refund', cat: 'Entertainment & Travel', amt: -3450 },
      { desc: 'BigBasket Missing Item Refund', cat: 'Groceries', amt: -320 },
      { desc: 'Uber Ride Fare Adjustment Refund', cat: 'Uncategorised', amt: -210 },
    ];
    const r1 = refundPool[m.month % refundPool.length];
    rows.push({
      rowId: rowId++,
      txDate: formatDate(m.year, m.month, Math.min(26, m.days)),
      description: r1.desc,
      category: r1.cat,
      amount: r1.amt,
    });
    if (m.month % 2 === 1) {
      const r2 = refundPool[(m.month + 2) % refundPool.length];
      rows.push({
        rowId: rowId++,
        txDate: formatDate(m.year, m.month, Math.min(22, m.days)),
        description: r2.desc,
        category: r2.cat,
        amount: r2.amt,
      });
    }
  }

  // 5. Deliberately inject 14 exact duplicate rows (e.g. UPI double-post edge case)
  const duplicateIndices = [12, 47, 89, 134, 178, 211, 256, 294, 330, 371, 405, 439, 468, 492];
  for (const idx of duplicateIndices) {
    if (rows[idx]) {
      rows.push({
        ...rows[idx],
        rowId: rowId++,
      });
    }
  }

  return rows;
}

export function runCleaningPipeline(rawRows: RawExpenseRow[]): PipelineAuditResult {
  const seenKeys = new Set<string>();
  const cleanedRows: ExpenseRecord[] = [];
  const autoCategorisedSamples: PipelineAuditResult['autoCategorisedSamples'] = [];

  let duplicatesRemoved = 0;
  let duplicateNetValue = 0;
  let autoCategorisedCount = 0;
  let refundCount = 0;
  let totalRefundValue = 0;

  const monthlyStats = new Map<
    string,
    {
      rawRowCount: number;
      cleanedRowCount: number;
      duplicatesRemoved: number;
      rawNetTotal: number;
      duplicateNetValue: number;
      cleanedNetTotal: number;
      hasMonthEndBoundary: boolean;
    }
  >();

  const monthEndSet = new Set<string>();
  const monthLastDayLookup: Record<string, string> = {
    '2025-12': '2025-12-31',
    '2026-01': '2026-01-31',
    '2026-02': '2026-02-28',
    '2026-03': '2026-03-31',
    '2026-04': '2026-04-30',
    '2026-05': '2026-05-31',
    '2026-06': '2026-06-30',
    '2026-07': '2026-07-31',
    '2026-08': '2026-08-31',
    '2026-09': '2026-09-30',
    '2026-10': '2026-10-31',
    '2026-11': '2026-11-30',
  };

  let nextId = 1;

  for (const row of rawRows) {
    const monthKey = row.txDate.slice(0, 7);
    if (!monthlyStats.has(monthKey)) {
      monthlyStats.set(monthKey, {
        rawRowCount: 0,
        cleanedRowCount: 0,
        duplicatesRemoved: 0,
        rawNetTotal: 0,
        duplicateNetValue: 0,
        cleanedNetTotal: 0,
        hasMonthEndBoundary: false,
      });
    }
    const mStat = monthlyStats.get(monthKey)!;
    mStat.rawRowCount += 1;
    mStat.rawNetTotal = Math.round((mStat.rawNetTotal + row.amount) * 100) / 100;

    const dedupKey = `${row.txDate}|${row.description.trim().toLowerCase()}|${row.amount.toFixed(2)}`;
    if (seenKeys.has(dedupKey)) {
      duplicatesRemoved += 1;
      duplicateNetValue = Math.round((duplicateNetValue + row.amount) * 100) / 100;
      mStat.duplicatesRemoved += 1;
      mStat.duplicateNetValue = Math.round((mStat.duplicateNetValue + row.amount) * 100) / 100;
      continue;
    }
    seenKeys.add(dedupKey);

    const trimmedCat = (row.category || '').trim();
    const needsAutoCat =
      !trimmedCat ||
      trimmedCat.toLowerCase() === 'uncategorised' ||
      trimmedCat.toLowerCase() === 'uncategorized' ||
      !isValidCategory(trimmedCat);

    const finalCategory: ExpenseCategory = needsAutoCat
      ? categoriseDescription(row.description)
      : trimmedCat;

    if (needsAutoCat) {
      autoCategorisedCount += 1;
      if (autoCategorisedSamples.length < 12) {
        autoCategorisedSamples.push({
          txDate: row.txDate,
          description: row.description,
          originalCategory: trimmedCat || '(blank)',
          assignedCategory: finalCategory,
          amount: row.amount,
        });
      }
    }

    const isRefund = row.amount < 0;
    if (isRefund) {
      refundCount += 1;
      totalRefundValue = Math.round((totalRefundValue + Math.abs(row.amount)) * 100) / 100;
    }

    if (monthLastDayLookup[monthKey] === row.txDate) {
      mStat.hasMonthEndBoundary = true;
      monthEndSet.add(row.txDate);
    }

    mStat.cleanedRowCount += 1;
    mStat.cleanedNetTotal = Math.round((mStat.cleanedNetTotal + row.amount) * 100) / 100;

    cleanedRows.push({
      id: nextId++,
      txDate: row.txDate,
      description: row.description.trim(),
      category: finalCategory,
      amount: row.amount,
      isRefund,
      wasUncategorised: needsAutoCat,
      source: 'seed',
    });
  }

  cleanedRows.sort((a, b) => (a.txDate < b.txDate ? 1 : a.txDate > b.txDate ? -1 : b.id - a.id));

  const monthlyReconciliation: MonthlyReconciliationRow[] = Array.from(monthlyStats.entries())
    .sort(([a], [b]) => (a < b ? -1 : 1))
    .map(([month, s]) => {
      const expectedClean = Math.round((s.rawNetTotal - s.duplicateNetValue) * 100) / 100;
      const variance = Math.round((s.cleanedNetTotal - expectedClean) * 100) / 100;
      return {
        month,
        rawRowCount: s.rawRowCount,
        cleanedRowCount: s.cleanedRowCount,
        duplicatesRemoved: s.duplicatesRemoved,
        rawNetTotal: s.rawNetTotal,
        duplicateNetValue: s.duplicateNetValue,
        cleanedNetTotal: s.cleanedNetTotal,
        variance,
        hasMonthEndBoundary: s.hasMonthEndBoundary,
      };
    });

  const totalVariance =
    Math.round(monthlyReconciliation.reduce((acc, row) => acc + Math.abs(row.variance), 0) * 100) /
    100;

  return {
    rawRows,
    cleanedRows,
    rawRowCount: rawRows.length,
    cleanedRowCount: cleanedRows.length,
    duplicatesRemoved,
    duplicateNetValue,
    autoCategorisedCount,
    autoCategorisedSamples,
    refundCount,
    totalRefundValue,
    monthEndBoundaryDates: Array.from(monthEndSet).sort(),
    monthlyReconciliation,
    totalVariance,
  };
}

export function expensesToCsv(
  rows: Array<{ txDate: string; description: string; category: string; amount: number; isRefund?: boolean }>
): string {
  const header = 'date,description,category,amount_inr,is_refund';
  const escape = (v: string) => `"${v.replace(/"/g, '""')}"`;
  const lines = rows.map(
    (r) =>
      `${r.txDate},${escape(r.description)},${escape(r.category)},${r.amount.toFixed(2)},${
        r.amount < 0 ? 'true' : 'false'
      }`
  );
  return [header, ...lines].join('\n');
}

export function generateDataQualityReportMarkdown(audit: PipelineAuditResult): string {
  const lines: string[] = [
    '# Data Quality & Reconciliation Audit Report',
    '',
    '## Pipeline Summary',
    `- **Raw Input Rows**: ${audit.rawRowCount}`,
    `- **Cleaned Output Rows**: ${audit.cleanedRowCount}`,
    `- **Exact Duplicates Removed**: ${audit.duplicatesRemoved} (Value removed: INR ${audit.duplicateNetValue.toLocaleString('en-IN')})`,
    `- **Uncategorised / Blank Rows Auto-Categorised**: ${audit.autoCategorisedCount}`,
    `- **Refund Entries Preserved (Negative Amounts)**: ${audit.refundCount} (Total Credits: INR ${audit.totalRefundValue.toLocaleString('en-IN')})`,
    `- **Month-End Boundary Dates Verified**: ${audit.monthEndBoundaryDates.join(', ')}`,
    `- **Cumulative Reconciliation Variance**: INR ${audit.totalVariance.toFixed(2)}`,
    '',
    '## Monthly Totals Reconciliation (Raw vs. Cleaned)',
    '| Month | Raw Rows | Duplicates | Cleaned Rows | Raw Net (INR) | Dup Value (INR) | Cleaned Net (INR) | Variance (INR) |',
    '| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
    ...audit.monthlyReconciliation.map(
      (m) =>
        `| ${m.month} | ${m.rawRowCount} | ${m.duplicatesRemoved} | ${m.cleanedRowCount} | ${m.rawNetTotal.toLocaleString('en-IN')} | ${m.duplicateNetValue.toLocaleString('en-IN')} | ${m.cleanedNetTotal.toLocaleString('en-IN')} | ${m.variance.toFixed(2)} |`
    ),
    '',
  ];
  return lines.join('\n');
}
