# teji

Backtest NSE index-option strategies with **India's real trading costs**. Every trade is charged exactly what a contract note would show, at the rates in force on the trade date.

> **तेजी** (*teji*): market slang for a rally.

Most backtests treat costs as a rounding error. In Indian options they aren't:

- **STT on option sales went up 50% on 1 April 2026**, from 0.10% to 0.15% of premium. On futures it went from 0.02% to 0.05%. A backtest using one flat rate gets either last year or this year wrong.
- **Exercised options carry a trap.** A long option that expires in the money pays 0.15% STT on its *intrinsic value*, not its premium.
- **For a one-lot trader, brokerage and GST often cost more than the STT.** On far out-of-the-money weeklies they can exceed the premium itself.

teji charges each fill line by line: STT, exchange transaction charges, IPFT, SEBI fee, stamp duty, GST and brokerage. Each comes from a dated schedule with its source. Every result shows gross profit, net profit and where the difference went.

> **Status: v0.1, started October 2026.** It covers index options on end-of-day data, from October 2024 onwards. It is a research tool, not investment advice, and it never places orders.

## Install

```bash
git clone https://github.com/ShubhamGarje99/teji
cd teji
uv sync            # or: pip install -e .
```

Python 3.10 or newer, on macOS, Linux or Windows.

## Try it without downloading anything

```bash
teji demo                          # short straddle on a synthetic NIFTY year
teji demo iron-condor --otm 1.5 --wing 1 --stop-loss 100 --report condor.html
```

```text
short straddle (1 lot) on NIFTY, 2025-01-06 to 2025-12-19 (250 days)
  Net P&L             ₹65,883   (13.2% on ₹5,00,000)
  Gross P&L           ₹71,270
  Charges              ₹5,388   (7.6% of gross)
                 brokerage ₹3,040, stt ₹1,268, gst ₹628, exchange ₹444
  Max drawdown     -₹1,69,520   (-26.3%)
  Cycles                   50   (68.0% profitable, worst -₹98,770)
  Sharpe                 0.60
```

The demo market is synthetic (see [How it's tested](#how-its-tested)). It shows how teji works, not how any strategy performs.

## Backtest on real NSE data

teji reads NSE's free end-of-day F&O **bhavcopy**, which has every contract's settlement price, open interest, lot size and the underlying's close.

```bash
teji fetch --from 2026-09-01 --to 2026-12-21        # cached in ~/.cache/teji
teji run short-strangle --symbol NIFTY --from 2026-09-01 --to 2026-12-21 \
    --otm 2 --stop-loss 100 --report strangle.html
```

`fetch` identifies itself, waits between requests, and remembers holidays so it never asks for them twice. NSE sometimes stalls automated downloads. If it does, download the "F&O - UDiFF Common Bhavcopy Final" files from [NSE's reports page](https://www.nseindia.com/all-reports-derivatives) in your browser, put them in a folder, and pass `--data that-folder`. Both the current UDiFF format (from July 2024) and the older CSV format are read.

### Sixteen real weeks

NIFTY, 1 September to 21 December 2026 (75 trading days), from NSE's bhavcopies. One lot (65 units), ₹20 per order brokerage, 0.25% slippage. Positions still open at the end are valued at NSE's settlement prices.

| Strategy | Gross P&L | Charges | Net P&L | Cycles won |
|---|---:|---:|---:|---:|
| Short straddle, held to expiry | -₹3,458 | ₹1,762 | -₹5,220 | 9 of 15 |
| Short strangle 2% out, stop at 100% of credit | ₹8,538 | ₹1,423 (16.7% of gross) | ₹7,115 | 11 of 18 |
| Iron condor 2% out, 1.5% wings | -₹21,743 | ₹1,809 | -₹23,551 | 12 of 15 |

Sixteen weeks is still far too short to judge any strategy. The point is the cost picture:
- **Charges took a sixth of the strangle's profit**, and ₹1,260 of the ₹1,423 was brokerage and GST, at one lot.
- **The iron condor won twelve cycles out of fifteen and still lost ₹23,551**, because its three losing cycles cost more than the twelve good ones made.
- **The straddle's charges made a small gross loss half as large again.**

The earlier two-month version of this table (1 September to 29 October) is kept in the [changelog](CHANGELOG.md).

### Entry rules

By default a strategy opens on the nearest expiry at least one day away, whenever it is flat. Three rules narrow that down:

| Flag | Enters only | Example |
|---|---|---|
| `--expiry weekly` or `--expiry monthly` | on that kind of expiry | `--expiry monthly` |
| `--min-days N` and `--max-days N` | when the expiry is that many calendar days away | `--min-days 20 --max-days 35` |
| `--weekday` | on those days of the week | `--weekday mon` or `--weekday mon,thu` |

```bash
teji run short-strangle --from 2026-09-01 --to 2026-12-21 --otm 2 --stop-loss 100 \
    --expiry monthly --min-days 20 --max-days 35 --weekday mon,tue,wed
```

A monthly expiry is the last one listed in its month, read from NSE's own listing, so holiday-shifted monthlies count: NIFTY's November 2026 monthly fell on Monday 23 November. A day that fails a rule is skipped rather than moved, so a Monday-only strategy waits a week when Monday is a holiday.

On the period above, that monthly strangle stopped out in all three cycles it finished and lost ₹69,235. NIFTY fell from 24,056 to 22,232 between September and early October, then rallied 7% between 19 October and 5 November, and a 2% strangle a month out was run over each time. The weekly 2% strangle in the table above, held for days rather than weeks, made ₹7,115 net over the same period.

## What one trade costs

```text
$ teji charges option sell 150.6 65 --date 2026-10-29
Sell 65 options at ₹150.6 on 29 Oct 2026 (zerodha)
  Brokerage                            ₹20.00
  Securities transaction tax           ₹14.68
  Exchange transaction charges          ₹3.48
  IPFT levy                             ₹0.00
  SEBI turnover fee                     ₹0.01
  Stamp duty                            ₹0.00
  GST                                   ₹4.23
  Total                                ₹42.40
```

Use `buy`, `sell` or `exercise`, and `--broker zerodha|upstox|none`.

## Write your own strategy

A strategy is any object with an `on_day(ctx)` method. It sees only that day's option chain, so it cannot peek at future prices.

```python
from teji import bhavcopy
from teji.cli import default_cache
from teji.engine import BacktestConfig, run_backtest
from teji.market import Market
from teji.metrics import summarize


class MondayStraddle:
    """Sell the at-the-money straddle on Mondays and hold it to expiry."""

    def on_day(self, ctx):
        if ctx.positions or ctx.date.weekday() != 0:
            return
        expiry = ctx.view.expiry_at_least(1)
        strike = ctx.view.atm_strike(expiry) if expiry else None
        if strike is None:
            return
        ctx.sell(ctx.view.contract(expiry, strike, "CE"), lots=1)
        ctx.sell(ctx.view.contract(expiry, strike, "PE"), lots=1)


frame = bhavcopy.load(default_cache(), symbol="NIFTY")  # where teji fetch saves files
result = run_backtest(Market(frame, "NIFTY"), MondayStraddle(), BacktestConfig(slippage=0.003))
print(summarize(result))
```

The built-in strategies (`ShortStraddle`, `ShortStrangle`, `IronCondor`) subclass `ExpiryCycle`, which handles entry (including the [entry rules](#entry-rules)), stop-loss and profit target. A new one only has to say which legs to open.

## How costs are computed

| Charge | Options | Futures | Paid on |
|---|---|---|---|
| STT, 1 Oct 2024 to 31 Mar 2026 | 0.10% of premium | 0.02% | sell side |
| STT, from 1 Apr 2026 | 0.15% of premium | 0.05% | sell side |
| STT on exercise | 0.125%, then 0.15% from 1 Apr 2026, of intrinsic value | n/a | holder of an ITM option |
| NSE transaction charge, 1 Oct 2024 to 28 Feb 2026 | 0.03503% of premium, plus IPFT ₹0.50/lakh | 0.00173%, plus IPFT ₹0.10/lakh | both sides |
| NSE transaction charge, from 1 Mar 2026 (IPFT folded in) | 0.03553% of premium | 0.00183% | both sides |
| SEBI turnover fee | ₹10 per crore | ₹10 per crore | both sides |
| Stamp duty | 0.003% of premium | 0.002% | buy side |
| GST | 18% of brokerage, exchange charges, IPFT and SEBI fee | same | both sides |

Sources: NSE's [STT page](https://www.nseindia.com/static/products-services/equity-derivatives-securities-transaction-tax) (Finance Act 2026 table, last updated 1 April 2026), and the published charge schedules of [Zerodha](https://zerodha.com/charges/) and [Upstox](https://upstox.com/brokerage-charges/), checked 30 October 2026 and again on 22 December 2026, with no changes. Brokerage is a broker preset: ₹20 per order for options, and 0.03% capped at ₹20 for futures (Zerodha). Dates before 1 October 2024 are refused rather than costed at the wrong rates.

## How the backtest works

Each trading day, in order:

1. **The strategy acts.** Orders fill at the day's close, moved against the strategy by the slippage allowance (0.25% of premium by default, at least one ₹0.05 tick). Each fill is charged in full.
2. **Expiring positions settle** at intrinsic value against the underlying's close. Expiry dates come from NSE's *actual* expiry column, so holiday-shifted expiries settle on the right day.
3. **Everything else is marked** at NSE's settlement price, and equity is recorded.

A *cycle* runs from opening a position while flat to being flat again. Its P&L is net of every charge.

## How it's tested

- **Charges against hand-worked contract notes.** Each test spells out the arithmetic, including the boundary days of each rate change.
- **The engine against hand-worked cash flows.** A three-day straddle is checked rupee by rupee, through entry, mark to market and assignment at expiry.
- **An accounting identity.** Final equity must equal capital plus every trade, settlement and charge, plus the value of open positions.
- **A synthetic market that has to obey the rules.** Its options obey put-call parity, settle at intrinsic value at expiry, sit on the price tick, and include occasional gaps that hurt option sellers. It can be written out in NSE's UDiFF layout, so the real file-reading path is tested end to end.
- **Real NSE files.** The parser is checked against the real UDiFF bhavcopy, with its 34 columns, real lot sizes and holiday-shifted expiries.

## Limitations

- **End-of-day only.** Fills happen at the close, and stop-losses are checked on closing prices. A real intraday stop fills earlier, at a different price.
- **Margin isn't modelled.** Capital is only the base for returns; margin estimates are on the [roadmap](ROADMAP.md).
- **Index options only.** Stock options settle physically, which isn't handled yet.
- **Slippage is a flat percentage.** Real spreads widen on illiquid strikes and in fast markets.

## Data notice

NSE's data belongs to NSE. teji downloads it to a local cache for your own analysis, and never stores or redistributes it. Check NSE's terms of use for anything beyond personal research.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Charge discrepancies against a real contract note are especially valuable.

## License

MIT
