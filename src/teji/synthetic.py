"""A synthetic NSE-style options market, for tests and demos.

Real bhavcopies can't ship with the project (NSE's data is NSE's), and tests
need data whose every price is known. This module simulates an index with
weekly expiries and prices its option chain with Black-Scholes. Implied
volatility carries a smile and sits a little above realised volatility, as it
usually does in index options.

The result has exactly the same columns as a parsed bhavcopy, and
:func:`write_bhavcopies` can save it in NSE's UDiFF layout. So the same code
path that reads real files can be exercised end to end without them.

It is a demo of the machinery, not evidence about any strategy.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from teji.bhavcopy import COLUMNS, file_name

TICK = 0.05


def market(
    start: date = date(2025, 1, 6),
    days: int = 250,
    spot: float = 24000.0,
    realised_vol: float = 0.12,
    implied_premium: float = 1.10,
    jump_probability: float = 0.02,
    jump_size: float = 0.025,
    symbol: str = "NIFTY",
    expiry_weekday: int = 1,
    strike_step: float = 50.0,
    strikes_each_side: int = 40,
    expiries_listed: int = 4,
    lot_size: int = 75,
    seed: int | None = None,
) -> pd.DataFrame:
    """Simulate ``days`` trading days of an index option chain.

    The index follows a driftless geometric Brownian motion with
    ``realised_vol``, plus a gap of typical size ``jump_size`` on a
    ``jump_probability`` share of days. Those gaps are what hurt option sellers
    in real markets. Options are priced at the diffusion volatility times
    ``implied_premium``, plus a volatility smile and slow day-to-day noise.
    Expiries fall weekly on ``expiry_weekday`` (Monday is 0, so 1 is Tuesday).
    """
    rng = np.random.default_rng(seed)
    dates = list(_trading_days(start, days))
    shocks = rng.standard_normal(len(dates))
    jumps = (rng.random(len(dates)) < jump_probability) * rng.normal(0, jump_size, len(dates))
    dt = 1 / 252
    drift = -0.5 * realised_vol**2 * dt
    path = spot * np.exp(np.cumsum(drift + realised_vol * np.sqrt(dt) * shocks + jumps))
    level = 1.0
    frames = []
    for i, today in enumerate(dates):
        level = 0.9 * level + 0.1 * math.exp(rng.normal(0, 0.15))
        iv_today = realised_vol * implied_premium * level
        frames.append(
            _chain(
                today,
                path[i],
                iv_today,
                symbol,
                expiry_weekday,
                strike_step,
                strikes_each_side,
                expiries_listed,
                lot_size,
                rng,
            )
        )
    return pd.concat(frames, ignore_index=True)[COLUMNS]


def write_bhavcopies(frame: pd.DataFrame, folder: Path) -> list[Path]:
    """Save a market as one UDiFF-layout bhavcopy CSV per day, named as NSE names them."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for day, rows in frame.groupby("date"):
        option = rows["kind"] == "OPT"
        udiff = pd.DataFrame(
            {
                "TradDt": [f"{d:%Y-%m-%d}" for d in rows["date"]],
                "BizDt": [f"{d:%Y-%m-%d}" for d in rows["date"]],
                "Sgmt": "FO",
                "Src": "NSE",
                "FinInstrmTp": np.where(option, "IDO", "IDF"),
                "TckrSymb": rows["symbol"],
                "XpryDt": [f"{d:%Y-%m-%d}" for d in rows["expiry"]],
                "FininstrmActlXpryDt": [f"{d:%Y-%m-%d}" for d in rows["expiry"]],
                "StrkPric": rows["strike"],
                "OptnTp": rows["right"],
                "OpnPric": rows["open"],
                "HghPric": rows["high"],
                "LwPric": rows["low"],
                "ClsPric": rows["close"],
                "SttlmPric": rows["settle"],
                "UndrlygPric": rows["underlying"],
                "OpnIntrst": rows["open_interest"],
                "TtlTradgVol": rows["contracts"] * rows["lot_size"],
                "NewBrdLotQty": rows["lot_size"],
            }
        )
        path = folder / file_name(day).removesuffix(".zip")
        udiff.to_csv(path, index=False)
        paths.append(path)
    return paths


def black_scholes(spot, strike, years, vol, right):
    """Black-Scholes price with zero rates and dividends; vectorised over numpy arrays."""
    spot, strike, years, vol = (np.asarray(x, dtype=float) for x in (spot, strike, years, vol))
    call = np.asarray(right) == "CE"
    intrinsic = np.where(call, np.maximum(spot - strike, 0), np.maximum(strike - spot, 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        root = vol * np.sqrt(years)
        d1 = (np.log(spot / strike) + 0.5 * root**2) / root
        d2 = d1 - root
        call_price = spot * _norm_cdf(d1) - strike * _norm_cdf(d2)
        price = np.where(call, call_price, call_price - spot + strike)  # put-call parity
    return np.where(years > 0, price, intrinsic)


def _chain(today, spot, iv, symbol, expiry_weekday, step, each_side, listed, lot_size, rng):
    spot = round(float(spot), 2)  # NSE publishes, and settles against, a two-decimal close
    expiries = _next_expiries(today, expiry_weekday, listed)
    centre = round(spot / step) * step
    strikes = centre + step * np.arange(-each_side, each_side + 1)
    grid = [(e, k, r) for e in expiries for k in strikes for r in ("CE", "PE")]
    expiry = np.array([g[0] for g in grid], dtype=object)
    strike = np.array([g[1] for g in grid])
    right = np.array([g[2] for g in grid])
    years = np.array([(e - today).days / 365 for e in expiry])
    moneyness = np.log(strike / spot)
    smile = iv * (1 - 1.0 * moneyness + 4.0 * moneyness**2)
    fair = black_scholes(spot, strike, years, smile, right)
    # On expiry day NSE's settlement column holds the underlying's final settlement
    # value, and expiring options last trade near intrinsic (at least one tick).
    expiring = years == 0
    noisy = np.maximum(TICK, _to_tick(fair * (1 + rng.normal(0, 0.01, fair.size))))
    settle = np.where(expiring, spot, np.maximum(TICK, _to_tick(fair)))
    close = np.where(expiring, np.maximum(TICK, _to_tick(fair)), noisy)
    swing = np.abs(rng.normal(0, 0.03, fair.size))
    open_ = np.maximum(TICK, _to_tick(close * (1 + rng.normal(0, 0.02, fair.size))))
    distance = np.abs(moneyness) / max(iv, 1e-6)
    activity = np.exp(-4 * distance) * 20000
    return pd.DataFrame(
        {
            "date": today,
            "symbol": symbol,
            "kind": "OPT",
            "index": True,
            "expiry": expiry,
            "strike": strike,
            "right": right,
            "open": open_,
            "high": np.maximum(open_, close) * (1 + swing),
            "low": np.maximum(TICK, np.minimum(open_, close) * (1 - swing)),
            "close": close,
            "settle": settle,
            "underlying": spot,
            "lot_size": float(lot_size),
            "open_interest": np.round(activity * 5),
            "contracts": np.round(activity),
        }
    )


def _trading_days(start: date, count: int):
    day, found = start, 0
    while found < count:
        if day.weekday() < 5:
            yield day
            found += 1
        day += timedelta(days=1)


def _next_expiries(today: date, weekday: int, count: int) -> list[date]:
    first = today + timedelta(days=(weekday - today.weekday()) % 7)
    return [first + timedelta(weeks=i) for i in range(count)]


def _to_tick(price: np.ndarray) -> np.ndarray:
    return np.round(np.asarray(price) / TICK) * TICK


def _norm_cdf(x: np.ndarray) -> np.ndarray:
    """Standard normal CDF via Abramowitz and Stegun 7.1.26 (error below 1.5e-7)."""
    x = np.asarray(x, dtype=float)
    z = np.abs(x) / math.sqrt(2)
    t = 1 / (1 + 0.3275911 * z)
    poly = t * (
        0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429)))
    )
    erf = 1 - poly * np.exp(-z * z)
    return 0.5 * (1 + np.sign(x) * erf)
