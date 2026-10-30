# Changelog

## 0.1.0 (2026-10-30)

First release.

- Charges for NSE equity derivatives from dated schedules: STT (including on exercised options), exchange transaction charges, IPFT, SEBI fee, stamp duty, GST and brokerage. The schedules cover 1 October 2024 onwards, including the March 2026 IPFT merge and the April 2026 STT rise
- NSE F&O bhavcopy reader for both the UDiFF format (from July 2024) and the legacy CSV, plus a cached, polite downloader
- End-of-day backtest engine for index options: fills with slippage, expiry settlement at intrinsic value, mark to market at settlement prices, and per-cycle results
- Strategies: short straddle, short strangle and iron condor, with stop-loss and profit target
- Metrics and an HTML report: net and gross P&L, charges by line item, drawdown, monthly P&L
- `teji` command line: `charges`, `fetch`, `run` and `demo`
- Synthetic option market for tests and demos, writable in NSE's UDiFF layout
