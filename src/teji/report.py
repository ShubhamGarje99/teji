"""A self-contained HTML report: equity, drawdown, monthly P&L and where the charges went."""

from __future__ import annotations

import base64
import html
import io
from datetime import datetime, timezone

import pandas as pd
from matplotlib.figure import Figure

from teji import __version__
from teji.charges import RATE_SCHEDULE
from teji.engine import BacktestResult
from teji.metrics import monthly_pnl, summarize

_STYLE = """
body { font: 15px/1.5 system-ui, sans-serif; color: #1f2328; max-width: 1000px;
       margin: 32px auto; padding: 0 16px; }
h1 { font-size: 22px; margin-bottom: 4px; }
h2 { font-size: 17px; margin-top: 32px; }
.meta { color: #59636e; margin-top: 0; }
img { width: 100%; border: 1px solid #d1d9e0; }
table { border-collapse: collapse; margin: 8px 0 16px; }
td, th { padding: 4px 14px 4px 0; text-align: left; border-bottom: 1px solid #eaeef2; }
td.num { font-variant-numeric: tabular-nums; text-align: right; }
.neg { color: #cf222e; }
.warn { background: #fff8c5; border: 1px solid #d4a72c; padding: 8px 12px; }
.note { color: #59636e; font-size: 13px; }
footer { color: #59636e; font-size: 13px; margin-top: 32px; }
"""

_LINE_ITEMS = {
    "stt": "Securities transaction tax",
    "exchange": "Exchange transaction charges",
    "ipft": "IPFT levy",
    "sebi": "SEBI turnover fee",
    "stamp": "Stamp duty",
    "gst": "GST",
    "brokerage": "Brokerage",
}


def inr(amount: float | None, decimals: int = 0) -> str:
    """Format rupees with Indian digit grouping: ₹12,34,567."""
    if amount is None:
        return "n/a"
    sign = "-" if amount < 0 else ""
    whole, _, fraction = f"{abs(amount):.{decimals}f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    return f"{sign}₹{whole}" + (f".{fraction}" if fraction else "")


def backtest_report(result: BacktestResult, data_note: str = "") -> str:
    """The full HTML report for a backtest."""
    s = summarize(result)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pct = lambda x: "n/a" if x is None else f"{100 * x:.1f}%"  # noqa: E731
    headline = [
        ("Net P&L, after all charges", _money(s["net_pnl"])),
        ("Return on capital", f"{pct(s['return'])} of {inr(s['capital'])}"),
        ("Gross P&L, before charges", _money(s["gross_pnl"])),
        ("Charges", _charges_context(s)),
        ("Max drawdown", f"{_money(s['max_drawdown'])} ({pct(s['max_drawdown_pct'])})"),
        (
            "Sharpe ratio (daily, annualised)",
            "n/a" if s["sharpe"] is None else f"{s['sharpe']:.2f}",
        ),
        ("Cycles / profitable", f"{s['cycles']} / {pct(s['win_rate'])}"),
        ("Average win / average loss", f"{_money(s['average_win'])} / {_money(s['average_loss'])}"),
        ("Worst cycle", _money(s["worst_cycle"])),
    ]
    breakdown = s["charges_breakdown"]
    charge_rows = [
        (label, inr(breakdown[key]), pct(breakdown[key] / s["charges"]) if s["charges"] else "n/a")
        for key, label in sorted(_LINE_ITEMS.items(), key=lambda kv: -breakdown[kv[0]])
    ]
    months = monthly_pnl(result)
    cycles = result.cycles[-40:]
    cycle_rows = [
        (f"{c.opened} to {c.closed}", _money(c.pnl), inr(c.charges), c.exit) for c in cycles
    ]
    schedules = "".join(
        f"<li>From {r.effective_from:%d %b %Y}: {html.escape(r.basis)}</li>" for r in RATE_SCHEDULE
    )
    config = result.config
    assumptions = [
        f"Fills at the day's closing price, moved {100 * config.slippage:.2f}% "
        "(at least ₹0.05) against the strategy for the bid-ask spread.",
        f"Brokerage: {html.escape(config.broker.name)}. Statutory charges use the schedule "
        f"in force on each trade date:<ul>{schedules}</ul>",
        "Expiring options settle at intrinsic value against the underlying's close; in-the-money "
        "holders pay STT on that value.",
        "Margin is not modelled: capital is only the base for returns.",
    ]
    if data_note:
        assumptions.insert(0, html.escape(data_note))
    warnings = "".join(f'<p class="warn">⚠ {html.escape(w)}</p>' for w in result.warnings[:10])
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{html.escape(s['strategy'])} on {html.escape(s['symbol'])}</title>"
        f"<style>{_STYLE}</style></head><body>"
        f"<h1>{html.escape(s['strategy'])} on {html.escape(s['symbol'])}</h1>"
        f"<p class='meta'>{s['start']} to {s['end']}, {s['trading_days']} trading days. "
        f"Generated {stamp}.</p>{warnings}"
        f"<img alt='Equity and drawdown' src='data:image/png;base64,{_equity_png(result)}'>"
        f"{_table(headline)}"
        "<h2>Where the charges went</h2>"
        f"{_table(charge_rows)}"
        "<h2>Monthly P&amp;L</h2>"
        f"{_table([(month, _money(v)) for month, v in months.items()])}"
        f"<h2>Last {len(cycles)} cycles</h2>"
        f"{_table(cycle_rows)}"
        "<h2>Assumptions</h2><ul>"
        + "".join(f"<li>{a}</li>" for a in assumptions)
        + "</ul><p class='note'>A backtest describes the past under these assumptions. "
        "It is not a forecast, and not investment advice.</p>"
        f"<footer>teji {__version__}</footer></body></html>"
    )


def _charges_context(s: dict) -> str:
    share = s["charges_share_of_gross"]
    if share is None:
        return f"{inr(s['charges'])} (on top of a gross loss)"
    return f"{inr(s['charges'])} ({100 * share:.1f}% of gross)"


def _money(amount: float | None) -> str:
    text = inr(amount)
    return f"<span class='neg'>{text}</span>" if amount is not None and amount < 0 else text


def _table(rows: list[tuple]) -> str:
    body = "".join(
        "<tr>"
        + f"<th>{html.escape(str(row[0]))}</th>"
        + "".join(f"<td class='num'>{cell}</td>" for cell in row[1:])
        + "</tr>"
        for row in rows
    )
    return f"<table>{body}</table>"


def _equity_png(result: BacktestResult) -> str:
    equity = result.equity.copy()
    equity.index = pd.to_datetime(equity.index)
    drawdown = equity - equity.cummax()
    fig = Figure(figsize=(10, 5), dpi=100)
    top, bottom = fig.subplots(2, 1, sharex=True, height_ratios=(3, 1))
    top.plot(equity.index, equity / 1e5, color="#1f6feb", linewidth=1.4)
    top.axhline(result.config.capital / 1e5, color="#8c959f", linewidth=0.8, linestyle="--")
    top.set_ylabel("Equity (₹ lakh)")
    bottom.fill_between(drawdown.index, drawdown / 1e5, 0, color="#cf222e", alpha=0.35, linewidth=0)
    bottom.set_ylabel("Drawdown")
    for ax in (top, bottom):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#eaeef2")
    fig.tight_layout()
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png")
    return base64.b64encode(buffer.getvalue()).decode("ascii")
