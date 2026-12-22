"""Command line: ``teji charges``, ``teji fetch``, ``teji run`` and ``teji demo``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from teji import __version__, bhavcopy, synthetic
from teji.charges import BROKERS, UnsupportedDate, exercise_charges, trade_charges
from teji.engine import BacktestConfig, BacktestError, run_backtest
from teji.market import Market
from teji.metrics import summarize
from teji.report import _LINE_ITEMS, backtest_report, inr
from teji.strategies import EXPIRY_TYPES, STRATEGIES, WEEKDAYS


def default_cache() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "teji" / "bhavcopy"


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except (OSError, ValueError, BacktestError, UnsupportedDate) as error:
        print(f"teji: error: {error}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="teji",
        description="Backtest NSE index-option strategies with India's real trading costs.",
    )
    parser.add_argument("--version", action="version", version=f"teji {__version__}")
    commands = parser.add_subparsers(required=True, metavar="command")

    charges = commands.add_parser("charges", help="what one trade costs, line by line")
    charges.add_argument("instrument", choices=["option", "future"])
    charges.add_argument("side", choices=["buy", "sell", "exercise"])
    charges.add_argument(
        "price", type=float, help="premium, futures price, or intrinsic value if exercised"
    )
    charges.add_argument("quantity", type=int, help="units, e.g. 75 for one NIFTY lot of 75")
    charges.add_argument("--date", type=_date, default=date.today(), help="trade date (today)")
    charges.add_argument("--broker", choices=sorted(BROKERS), default="zerodha")
    charges.set_defaults(run=_run_charges)

    fetch = commands.add_parser("fetch", help="download NSE F&O bhavcopies into the local cache")
    _add_range(fetch)
    fetch.add_argument("--cache", type=Path, default=default_cache(), help="(%(default)s)")
    fetch.set_defaults(run=_run_fetch)

    run = commands.add_parser("run", help="backtest a strategy on downloaded bhavcopies")
    run.add_argument("strategy", choices=sorted(STRATEGIES))
    run.add_argument("--symbol", default="NIFTY")
    _add_range(run)
    run.add_argument("--data", type=Path, default=default_cache(), help="bhavcopy folder")
    run.add_argument("--lot-size", type=int, help="needed only for pre-July-2024 bhavcopies")
    _add_strategy_options(run)
    run.set_defaults(run=_run_backtest)

    demo = commands.add_parser("demo", help="backtest on a synthetic market, no download needed")
    demo.add_argument("strategy", nargs="?", choices=sorted(STRATEGIES), default="short-straddle")
    demo.add_argument("--days", type=int, default=250)
    demo.add_argument("--seed", type=int, default=4, help="(4: a middling year, not a lucky one)")
    _add_strategy_options(demo)
    demo.set_defaults(run=_run_demo)
    return parser


def _add_range(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--from", dest="start", type=_date, required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--to", dest="end", type=_date, required=True, metavar="YYYY-MM-DD")


def _add_strategy_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--lots", type=int, default=1)
    parser.add_argument("--capital", type=float, default=500_000.0, help="₹ (500000)")
    parser.add_argument("--slippage", type=float, default=0.25, help="%% of premium (0.25)")
    parser.add_argument("--broker", choices=sorted(BROKERS), default="zerodha")
    parser.add_argument("--min-days", type=int, default=1, help="minimum days to expiry (1)")
    parser.add_argument("--max-days", type=int, help="maximum days to expiry, e.g. 7")
    parser.add_argument(
        "--expiry", choices=EXPIRY_TYPES, default="any", help="which expiries to trade (any)"
    )
    parser.add_argument(
        "--weekday", type=_weekdays, help="enter only on these days, e.g. mon or mon,thu"
    )
    parser.add_argument("--stop-loss", type=float, help="%% of credit, e.g. 50")
    parser.add_argument("--target", type=float, help="%% of credit kept, e.g. 50")
    parser.add_argument("--otm", type=float, default=2.0, help="strangle/condor distance, %% (2)")
    parser.add_argument("--wing", type=float, default=2.0, help="condor wing width, %% (2)")
    parser.add_argument("--report", type=Path, help="write an HTML report here")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")


def _weekdays(text: str) -> frozenset[int]:
    names = [name.strip().lower()[:3] for name in text.split(",") if name.strip()]
    unknown = [name for name in names if name not in WEEKDAYS]
    if unknown or not names:
        raise argparse.ArgumentTypeError(f"expected trading days like mon or mon,thu, got {text!r}")
    return frozenset(WEEKDAYS.index(name) for name in names)


def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a date like 2026-10-30, got {text!r}") from None


def _run_charges(args: argparse.Namespace) -> int:
    broker = BROKERS[args.broker]
    if args.side == "exercise":
        if args.instrument != "option":
            raise ValueError("only options are exercised")
        cost = exercise_charges(args.date, args.price, args.quantity, holder=True, broker=broker)
        what = f"Exercise of {args.quantity} in-the-money options, intrinsic ₹{args.price:g}"
    else:
        cost = trade_charges(
            args.date, args.instrument, args.side, args.price, args.quantity, broker
        )
        what = f"{args.side.title()} {args.quantity} {args.instrument}s at ₹{args.price:g}"
    print(f"{what} on {args.date:%d %b %Y} ({broker.name})")
    for key, label in {"brokerage": "Brokerage", **_LINE_ITEMS}.items():
        print(f"  {label:<30} {inr(getattr(cost, key), 2):>12}")
    print(f"  {'Total':<30} {inr(cost.total, 2):>12}")
    return 0


def _run_fetch(args: argparse.Namespace) -> int:
    paths = bhavcopy.fetch(args.start, args.end, args.cache, progress=print)
    print(f"{len(paths)} bhavcopies in {args.cache}")
    return 0


def _run_backtest(args: argparse.Namespace) -> int:
    if not args.data.is_dir():
        raise ValueError(
            f"no bhavcopy folder at {args.data}; download data first with: "
            f"teji fetch --from {args.start} --to {args.end}"
        )
    frame = bhavcopy.load(args.data, start=args.start, end=args.end, symbol=args.symbol)
    if frame.empty:
        raise ValueError(
            f"no {args.symbol} options between {args.start} and {args.end} in {args.data}; "
            "download them first with: teji fetch --from ... --to ..."
        )
    market = Market(frame, args.symbol, lot_size=args.lot_size)
    note = f"Data: NSE F&O bhavcopies from {args.data}."
    return _backtest(market, args, note)


def _run_demo(args: argparse.Namespace) -> int:
    frame = synthetic.market(days=args.days, seed=args.seed)
    note = (
        "Data: a SYNTHETIC market from teji.synthetic, where implied volatility runs above "
        "realised. It shows how the machinery works, not how any strategy performs."
    )
    print("Synthetic market: results show the machinery, not real performance.\n")
    return _backtest(Market(frame, "NIFTY"), args, note)


def _backtest(market: Market, args: argparse.Namespace, data_note: str) -> int:
    options = {
        "lots": args.lots,
        "min_days": args.min_days,
        "max_days": args.max_days,
        "weekdays": args.weekday,
        "expiry": args.expiry,
    }
    if args.stop_loss is not None:
        options["stop_loss"] = args.stop_loss / 100
    if args.target is not None:
        options["profit_target"] = args.target / 100
    if args.strategy in ("short-strangle", "iron-condor"):
        options["otm"] = args.otm / 100
    if args.strategy == "iron-condor":
        options["wing"] = args.wing / 100
    strategy = STRATEGIES[args.strategy](**options)
    config = BacktestConfig(
        capital=args.capital, slippage=args.slippage / 100, broker=BROKERS[args.broker]
    )
    start, end = getattr(args, "start", None), getattr(args, "end", None)
    result = run_backtest(market, strategy, config, start=start, end=end)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(backtest_report(result, data_note), encoding="utf-8")
    summary = summarize(result)
    if args.json:
        print(json.dumps(summary, indent=2, default=str))
        return 0
    _print_summary(summary)
    if args.report:
        print(f"\nReport written to {args.report}")
    return 0


def _print_summary(s: dict) -> None:
    pct = lambda x: "n/a" if x is None else f"{100 * x:.1f}%"  # noqa: E731
    print(
        f"{s['strategy']} on {s['symbol']}, {s['start']} to {s['end']} ({s['trading_days']} days)"
    )
    print(f"  Net P&L        {inr(s['net_pnl']):>12}   ({pct(s['return'])} on {inr(s['capital'])})")
    print(f"  Gross P&L      {inr(s['gross_pnl']):>12}")
    share = s["charges_share_of_gross"]
    context = f"{pct(share)} of gross" if share is not None else "on top of a gross loss"
    print(f"  Charges        {inr(s['charges']):>12}   ({context})")
    top = sorted(_LINE_ITEMS, key=lambda k: -s["charges_breakdown"][k])[:4]
    print("                 " + ", ".join(f"{k} {inr(s['charges_breakdown'][k])}" for k in top))
    print(f"  Max drawdown   {inr(s['max_drawdown']):>12}   ({pct(s['max_drawdown_pct'])})")
    worst = inr(s["worst_cycle"])
    print(f"  Cycles         {s['cycles']:>12}   ({pct(s['win_rate'])} profitable, worst {worst})")
    sharpe = "n/a" if s["sharpe"] is None else f"{s['sharpe']:.2f}"
    print(f"  Sharpe         {sharpe:>12}")
    for warning in s["warnings"][:5]:
        print(f"  warning: {warning}")


if __name__ == "__main__":
    raise SystemExit(main())
