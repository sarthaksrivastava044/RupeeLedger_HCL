import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_MONTHLY_BUDGETS,
  categoriseDescription,
  generateRawExpensesDataset,
  runCleaningPipeline,
} from './expensePipeline.ts';
import {
  computeCategoryBreakdown,
  computeFutureProjection,
  computeKpis,
  computeMonthlyTrend,
  filterExpenses,
  getHighUtilizationCategories,
  validateExpenseInput,
} from './analytics.ts';

test('deterministic 12-month INR dataset contains ~500 rows and all deliberate edge cases', () => {
  const raw = generateRawExpensesDataset();
  assert.ok(raw.length >= 490 && raw.length <= 560, `Expected ~500 rows, got ${raw.length}`);

  const audit = runCleaningPipeline(raw);
  assert.ok(audit.duplicatesRemoved >= 10, 'Expected deliberate duplicates removed');
  assert.ok(audit.autoCategorisedCount >= 20, 'Expected uncategorised rows auto-categorised');
  assert.ok(audit.refundCount >= 12, 'Expected negative refund entries preserved');
  assert.equal(audit.totalVariance, 0, 'Monthly reconciliation variance must be exact 0.00');

  // Verify month-end boundary dates (31st Jan, 28th Feb, 31st Mar)
  assert.ok(audit.monthEndBoundaryDates.includes('2026-01-31'));
  assert.ok(audit.monthEndBoundaryDates.includes('2026-02-28'));
  assert.ok(audit.monthEndBoundaryDates.includes('2026-03-31'));
});

test('keyword auto-categoriser accurately maps Indian merchants', () => {
  assert.equal(categoriseDescription('Swiggy Late Night Biryani'), 'Dining & Food');
  assert.equal(categoriseDescription('BigBasket Weekly Fruits'), 'Groceries');
  assert.equal(categoriseDescription('BESCOM Monthly Electricity'), 'Utilities & Bills');
  assert.equal(categoriseDescription('Uber Ride to Airport'), 'Transport & Fuel');
  assert.equal(categoriseDescription('Apollo Pharmacy Order'), 'Healthcare');
  assert.equal(categoriseDescription('IndiGo Flight BLR to DEL'), 'Entertainment & Travel');
});

test('KPI calculations handle positive spend, negative refunds, and budget breaches accurately', () => {
  const sample = [
    {
      id: 1,
      txDate: '2026-03-05',
      description: 'Swiggy Order',
      category: 'Dining & Food' as const,
      amount: 5000,
      isRefund: false,
      wasUncategorised: false,
      source: 'seed' as const,
    },
    {
      id: 2,
      txDate: '2026-03-14',
      description: 'Zomato Party',
      category: 'Dining & Food' as const,
      amount: 3000,
      isRefund: false,
      wasUncategorised: false,
      source: 'seed' as const,
    },
    {
      id: 3,
      txDate: '2026-03-16',
      description: 'Swiggy Refund',
      category: 'Dining & Food' as const,
      amount: -1000,
      isRefund: true,
      wasUncategorised: false,
      source: 'seed' as const,
    },
  ];

  // Net spend for Dining & Food in 2026-03 = 5000 + 3000 - 1000 = 7000 > budget 6500 -> 1 breach
  const kpis = computeKpis(sample, DEFAULT_MONTHLY_BUDGETS, {
    month: '2026-03',
    category: 'ALL',
  });
  assert.equal(kpis.totalSpend, 8000);
  assert.equal(kpis.totalRefunds, 1000);
  assert.equal(kpis.netSpend, 7000);
  assert.equal(kpis.budgetBreachCount, 1);

  const breakdown = computeCategoryBreakdown(sample, DEFAULT_MONTHLY_BUDGETS, {
    month: '2026-03',
    category: 'Dining & Food',
  });
  assert.equal(breakdown.length, 1);
  assert.equal(breakdown[0].isBreach, true);
  assert.equal(breakdown[0].variance, 500);

  const trend = computeMonthlyTrend(sample, DEFAULT_MONTHLY_BUDGETS, 'Dining & Food');
  assert.equal(trend.length, 1);
  assert.equal(trend[0].netSpend, 7000);
});

test('filterExpenses filters cleanly by month, category, and search query', () => {
  const audit = runCleaningPipeline(generateRawExpensesDataset());
  const marchDining = filterExpenses(audit.cleanedRows, {
    month: '2026-03',
    category: 'Dining & Food',
    search: 'Swiggy',
  });
  assert.ok(marchDining.length > 0);
  for (const row of marchDining) {
    assert.ok(row.txDate.startsWith('2026-03'));
    assert.equal(row.category, 'Dining & Food');
    assert.ok(row.description.toLowerCase().includes('swiggy'));
  }
});

test('validateExpenseInput rejects empty/invalid inputs and accepts valid INR transactions', () => {
  const emptyFail = validateExpenseInput({
    txDate: '2026-02-30',
    description: '',
    category: 'InvalidCat',
    amount: '0',
  });
  assert.equal(emptyFail.valid, false);
  assert.ok(emptyFail.errors.txDate);
  assert.ok(emptyFail.errors.description);
  assert.ok(emptyFail.errors.category);
  assert.ok(emptyFail.errors.amount);

  const validPass = validateExpenseInput({
    txDate: '2026-11-28',
    description: 'Blue Tokai Coffee Roasters',
    category: 'Dining & Food',
    amount: '1850',
    isRefund: false,
  });
  assert.equal(validPass.valid, true);
  assert.equal(validPass.parsed?.amount, 1850);
  assert.equal(validPass.parsed?.isRefund, false);

  const refundPass = validateExpenseInput({
    txDate: '2026-11-28',
    description: 'Amazon Return Refund',
    category: 'Shopping',
    amount: '1200',
    isRefund: true,
  });
  assert.equal(refundPass.valid, true);
  assert.equal(refundPass.parsed?.amount, -1200);
  assert.equal(refundPass.parsed?.isRefund, true);
});

test('getHighUtilizationCategories flags >=80% warning and >100% breach sorted descending', () => {
  const sampleBreakdown = [
    {
      category: 'Healthcare' as const,
      grossSpend: 3000,
      refunds: 0,
      netSpend: 3000,
      budget: 3800,
      variance: -800,
      utilizationPct: 78.9,
      isBreach: false,
      sharePct: 10,
      txCount: 2,
    },
    {
      category: 'Housing & Rent' as const,
      grossSpend: 25200,
      refunds: 0,
      netSpend: 25200,
      budget: 28000,
      variance: -2800,
      utilizationPct: 90,
      isBreach: false,
      sharePct: 50,
      txCount: 2,
    },
    {
      category: 'Dining & Food' as const,
      grossSpend: 7150,
      refunds: 0,
      netSpend: 7150,
      budget: 6500,
      variance: 650,
      utilizationPct: 110,
      isBreach: true,
      sharePct: 40,
      txCount: 8,
    },
  ];

  const alerts = getHighUtilizationCategories(sampleBreakdown, 80);
  assert.equal(alerts.length, 2);
  assert.equal(alerts[0].category, 'Dining & Food');
  assert.equal(alerts[0].alertLevel, 'breach');
  assert.equal(alerts[0].remainingBudget, 0);
  assert.equal(alerts[1].category, 'Housing & Rent');
  assert.equal(alerts[1].alertLevel, 'warning');
  assert.equal(alerts[1].remainingBudget, 2800);
});

test('computeFutureProjection computes exact OLS linear regression slope, R2, and end-of-month estimate', () => {
  // Exact linear upward sequence: Jan=10000, Feb=12000, Mar=14000, Apr=16000 -> slope=+2000/mo, R2=1.0, next pred=18000
  const synthetic = [
    { id: 1, txDate: '2026-01-31', description: 'M1', category: 'Shopping' as const, amount: 10000, isRefund: false, wasUncategorised: false, source: 'seed' as const },
    { id: 2, txDate: '2026-02-28', description: 'M2', category: 'Shopping' as const, amount: 12000, isRefund: false, wasUncategorised: false, source: 'seed' as const },
    { id: 3, txDate: '2026-03-31', description: 'M3', category: 'Shopping' as const, amount: 14000, isRefund: false, wasUncategorised: false, source: 'seed' as const },
    { id: 4, txDate: '2026-04-30', description: 'M4', category: 'Shopping' as const, amount: 16000, isRefund: false, wasUncategorised: false, source: 'seed' as const },
  ];

  const projection = computeFutureProjection(synthetic, DEFAULT_MONTHLY_BUDGETS, 'Shopping');
  assert.equal(projection.slopePerMonth, 2000);
  assert.equal(projection.rSquared, 1);
  assert.equal(projection.regressionEstimate, 18000);
  assert.equal(projection.trendDirection, 'rising');
  assert.equal(projection.status, 'over_budget');
  assert.ok(projection.series.length === 5);
});
