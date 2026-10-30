# Roadmap

Roughly in order. Each item becomes a GitHub issue when work starts.

## 0.2: closer to how options are really traded
- [ ] Intraday data: import minute candles exported from a broker, and support time-of-day entries and exits (the 9:20 straddle)
- [ ] Margin: estimate SPAN plus exposure margin per position, and report return on margin used rather than on a nominal capital figure
- [ ] Entry rules by days to expiry and weekday, and by expiry type (weekly or monthly)
- [ ] More strategies: butterflies, calendars, ratio spreads, and straddles with adjustments
- [ ] BSE SENSEX and BANKEX options: BSE bhavcopy parsing and BSE's charge schedule
- [ ] Charge schedules before October 2024, each with its source, so older data can be costed correctly

## 0.3: the numbers a trader files
- [ ] Tax view: F&O profit as non-speculative business income, turnover for tax-audit thresholds, and an export for the ITR
- [ ] Stock options, including physical settlement of in-the-money contracts at expiry
- [ ] Futures and futures-hedged strategies
- [ ] Several underlyings in one portfolio

## 0.4: exploring, not just running
- [ ] Parameter sweeps (strike distance, stop-loss, days to expiry) with a heat-map report
- [ ] Walk-forward testing, and bootstrapped trade sequences to show how lucky a result was
- [ ] A small web UI for running backtests and comparing reports

## Ongoing
- [ ] Documentation site with a worked example per strategy
- [ ] PyPI release
- [ ] Charge presets for more brokers
