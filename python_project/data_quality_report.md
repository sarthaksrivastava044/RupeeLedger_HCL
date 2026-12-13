# RupeeLedger — Data Quality & Monthly Reconciliation Report

## Executive Summary
- **Raw CSV Rows**: 81
- **Cleaned Rows Loaded**: 81
- **Exact Duplicates Removed**: 0 (Total INR 0.00)
- **Uncategorised / Missing Category Rows Logged**: 9 (Mode: Normalized to Uncategorised Bucket)
- **Refund Entries Preserved (Negative Amounts)**: 8 (Total Credits: INR 11,559.00)
- **Month-End Boundary Dates Verified (4 months)**: 2026-01-31, 2026-02-28, 2026-03-31, 2026-04-30
- **Max Monthly Reconciliation Variance**: INR 0.00 (**PASS**)

## Month-by-Month Reconciliation & Budget Breach Table
| Month | Raw Rows | Dups | Cleaned | Gross Spend (INR) | Refunds (INR) | Net Spend (INR) | Uncat (Cnt / INR) | Month-End Rows | Budget (INR) | Variance (INR) | Util % | Status | Recon Diff |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| 2026-01 | 20 | 0 | 20 | 98,715.00 | 2,920.00 | 95,795.00 | 2 / 4,400.00 | 2 | 88,000.00 | +7,795.00 | 108.9% | BREACHED | 0.00 |
| 2026-02 | 20 | 0 | 20 | 71,374.00 | 1,760.00 | 69,614.00 | 2 / 3,500.00 | 2 | 88,000.00 | -18,386.00 | 79.1% | WITHIN_BUDGET | 0.00 |
| 2026-03 | 21 | 0 | 21 | 111,944.00 | 5,149.00 | 106,795.00 | 3 / 4,251.00 | 2 | 88,000.00 | +18,795.00 | 121.4% | BREACHED | 0.00 |
| 2026-04 | 20 | 0 | 20 | 81,494.00 | 1,730.00 | 79,764.00 | 2 / 3,270.00 | 2 | 88,000.00 | -8,236.00 | 90.6% | NEAR_LIMIT | 0.00 |
