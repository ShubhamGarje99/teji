# Changelog

## Unreleased

- Entry rules for every built-in strategy: `--expiry weekly|monthly`, `--max-days` alongside `--min-days`, and `--weekday`. In Python, `ExpiryCycle(expiry=..., max_days=..., weekdays=...)` and `ExpiryCycle.choose_expiry`. Defaults keep the old behaviour, and the README results are unchanged.
- `DayView.is_monthly`: reads a month's monthly expiry from NSE's listing, so holiday-shifted monthlies (NIFTY, 23 November 2026) are recognised.
- Charge schedules re-checked on 22 December 2026 against NSE's STT page (last updated 1 April 2026) and the Zerodha and Upstox charge pages. No rate has changed since 30 October, so the schedules are unchanged.
- README results now cover 1 September to 21 December 2026 (75 trading days, 35 more NSE bhavcopies), up from 1 September to 29 October. Same strategies, settings and code; the 0.1.0 figures still reproduce on the shorter range. Those figures were:

  | Strategy | Gross P&L | Charges | Net P&L | Cycles won |
  |---|---:|---:|---:|---:|
  | Short straddle, held to expiry | -₹4,417 | ₹932 | -₹5,349 | 4 of 8 |
  | Short strangle 2% out, stop at 100% of credit | ₹3,153 | ₹773 | ₹2,379 | 6 of 10 |
  | Iron condor 2% out, 1.5% wings | -₹4,791 | ₹926 | -₹5,717 | 7 of 8 |

## 0.1.0 (2026-10-30)

First release.

- Charges for NSE equity derivatives from dated schedules: STT (including on exercised options), exchange transaction charges, IPFT, SEBI fee, stamp duty, GST and brokerage. The schedules cover 1 October 2024 onwards, including the March 2026 IPFT merge and the April 2026 STT rise
- NSE F&O bhavcopy reader for both the UDiFF format (from July 2024) and the legacy CSV, plus a cached, polite downloader
- End-of-day backtest engine for index options: fills with slippage, expiry settlement at intrinsic value, mark to market at settlement prices, and per-cycle results
- Strategies: short straddle, short strangle and iron condor, with stop-loss and profit target
- Metrics and an HTML report: net and gross P&L, charges by line item, drawdown, monthly P&L
- `teji` command line: `charges`, `fetch`, `run` and `demo`
- Synthetic option market for tests and demos, writable in NSE's UDiFF layout
