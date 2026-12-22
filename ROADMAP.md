# Roadmap

Roughly in order. Each item links to its GitHub issue, which has the scope and what "done" means.

## 0.2: closer to how options are really traded
- [ ] Intraday data: import minute candles exported from a broker, and support time-of-day entries and exits (the 9:20 straddle) ([#1](https://github.com/ShubhamGarje99/teji/issues/1))
- [ ] Margin: estimate SPAN plus exposure margin per position, and report return on margin used rather than on a nominal capital figure ([#2](https://github.com/ShubhamGarje99/teji/issues/2))
- [x] Entry rules by days to expiry and weekday, and by expiry type (weekly or monthly) ([#3](https://github.com/ShubhamGarje99/teji/issues/3))
- [ ] More strategies: butterflies, calendars, ratio spreads, and straddles with adjustments ([#4](https://github.com/ShubhamGarje99/teji/issues/4))
- [ ] BSE SENSEX and BANKEX options: BSE bhavcopy parsing and BSE's charge schedule ([#5](https://github.com/ShubhamGarje99/teji/issues/5))
- [ ] Charge schedules before October 2024, each with its source, so older data can be costed correctly ([#6](https://github.com/ShubhamGarje99/teji/issues/6))

## 0.3: the numbers a trader files
- [ ] Tax view: F&O profit as non-speculative business income, turnover for tax-audit thresholds, and an export for the ITR ([#7](https://github.com/ShubhamGarje99/teji/issues/7))
- [ ] Stock options, including physical settlement of in-the-money contracts at expiry ([#8](https://github.com/ShubhamGarje99/teji/issues/8))
- [ ] Futures and futures-hedged strategies ([#9](https://github.com/ShubhamGarje99/teji/issues/9))
- [ ] Several underlyings in one portfolio ([#10](https://github.com/ShubhamGarje99/teji/issues/10))

## 0.4: exploring, not just running
- [ ] Parameter sweeps (strike distance, stop-loss, days to expiry) with a heat-map report ([#11](https://github.com/ShubhamGarje99/teji/issues/11))
- [ ] Walk-forward testing, and bootstrapped trade sequences to show how lucky a result was ([#12](https://github.com/ShubhamGarje99/teji/issues/12))
- [ ] A small web UI for running backtests and comparing reports ([#13](https://github.com/ShubhamGarje99/teji/issues/13))

## Ongoing
- [ ] Documentation site with a worked example per strategy ([#14](https://github.com/ShubhamGarje99/teji/issues/14))
- [ ] PyPI release ([#15](https://github.com/ShubhamGarje99/teji/issues/15))
- [ ] Charge presets for more brokers ([#16](https://github.com/ShubhamGarje99/teji/issues/16))
- [ ] Re-check the charge schedules after the Union Budget on 1 February 2027 ([#17](https://github.com/ShubhamGarje99/teji/issues/17))
