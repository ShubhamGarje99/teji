"""Summary statistics for a backtest, with costs shown next to the profit they consumed."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from teji.engine import BacktestResult

TRADING_DAYS = 252


def summarize(result: BacktestResult) -> dict:
    """Headline numbers for a backtest, as plain floats and ints ready for JSON."""
    equity = result.equity
    capital = result.config.capital
    charges = result.charges
    net = float(equity.iloc[-1] - capital)
    gross = net + charges.total
    days = (equity.index[-1] - equity.index[0]).days
    drawdown = equity - equity.cummax()
    returns = equity.pct_change().dropna()
    cycles = [c.pnl for c in result.cycles]
    wins = [p for p in cycles if p > 0]
    losses = [p for p in cycles if p <= 0]
    final = float(equity.iloc[-1])
    return {
        "symbol": result.symbol,
        "strategy": result.strategy,
        "start": str(equity.index[0]),
        "end": str(equity.index[-1]),
        "trading_days": int(len(equity)),
        "capital": capital,
        "net_pnl": net,
        "gross_pnl": gross,
        "charges": charges.total,
        "charges_share_of_gross": charges.total / gross if gross > 0 else None,
        "return": net / capital,
        "annualised_return": (final / capital) ** (365 / days) - 1
        if days > 0 and final > 0
        else None,
        "max_drawdown": float(drawdown.min()),
        "max_drawdown_pct": float((drawdown / equity.cummax()).min()),
        "sharpe": _sharpe(returns),
        "cycles": len(cycles),
        "win_rate": len(wins) / len(cycles) if cycles else None,
        "average_win": float(np.mean(wins)) if wins else None,
        "average_loss": float(np.mean(losses)) if losses else None,
        "worst_cycle": float(min(cycles)) if cycles else None,
        "charges_breakdown": charges.as_dict(),
        "warnings": list(result.warnings),
    }


def monthly_pnl(result: BacktestResult) -> pd.Series:
    """Net profit per calendar month, from the change in equity."""
    equity = result.equity.copy()
    equity.index = pd.to_datetime(equity.index)
    month_end = equity.resample("ME").last()
    previous = month_end.shift(1).fillna(result.config.capital)
    pnl = month_end - previous
    pnl.index = pnl.index.strftime("%b %Y")
    return pnl


def _sharpe(returns: pd.Series) -> float | None:
    if len(returns) < 2 or returns.std() == 0:
        return None
    return float(returns.mean() / returns.std() * math.sqrt(TRADING_DAYS))
