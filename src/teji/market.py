"""Option chains for one underlying, served one trading day at a time."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd


@dataclass(frozen=True, order=True)
class Contract:
    """One option contract."""

    symbol: str
    expiry: date
    strike: float
    right: str
    """``"CE"`` for a call or ``"PE"`` for a put."""

    def intrinsic(self, spot: float) -> float:
        if self.right == "CE":
            return max(spot - self.strike, 0.0)
        return max(self.strike - spot, 0.0)

    def __str__(self) -> str:
        return f"{self.symbol} {self.expiry:%d %b %Y} {self.strike:g} {self.right}"


class DayView:
    """Everything known about one underlying's options at the close of one day.

    A strategy only ever receives the current day's view, so it cannot read
    prices from the future.

    On an expiry day NSE's bhavcopy puts the underlying's final settlement value
    in the settlement-price column of every expiring option, not the option's
    own price. Expiring contracts are therefore priced from their close and
    marked at intrinsic value, never from that column.
    """

    def __init__(self, symbol: str, day: date, chain: pd.DataFrame, lot_size: int | None = None):
        self.symbol = symbol
        self.date = day
        self._lot_override = lot_size
        keys = zip(chain["expiry"], chain["strike"].astype(float), chain["right"], strict=True)
        rows = zip(chain["close"], chain["settle"], chain["lot_size"], strict=True)
        self._quotes: dict[tuple[date, float, str], tuple[float, float, float]] = dict(
            zip(keys, rows, strict=True)
        )
        self.expiries: list[date] = sorted({e for e in chain["expiry"] if e >= day})
        underlying = chain["underlying"].dropna()
        self.spot: float | None = (
            float(underlying.median()) if len(underlying) else self._implied_spot()
        )

    def price(self, contract: Contract) -> float | None:
        """The day's traded close, or the settlement price if the contract didn't trade."""
        quote = self._quote(contract)
        if quote is None:
            return None
        close, settle, _ = quote
        if close > 0:
            return float(close)
        if contract.expiry == self.date:
            return self._intrinsic(contract)
        return float(settle) if settle > 0 else None

    def mark(self, contract: Contract) -> float | None:
        """The settlement price NSE publishes for marking to market, or the close if absent."""
        quote = self._quote(contract)
        if quote is None:
            return None
        if contract.expiry == self.date:
            return self._intrinsic(contract)
        close, settle, _ = quote
        if settle > 0:
            return float(settle)
        return float(close) if close > 0 else None

    def lot_size(self, expiry: date) -> int | None:
        if self._lot_override:
            return self._lot_override
        lots = [q[2] for k, q in self._quotes.items() if k[0] == expiry and q[2] > 0]
        return int(lots[0]) if lots else None

    def strikes(self, expiry: date, right: str) -> list[float]:
        """Strikes listed for ``expiry`` and ``right`` that have a usable price today."""
        return sorted(
            strike
            for (e, strike, r) in self._quotes
            if e == expiry and r == right and self.price(Contract(self.symbol, e, strike, r))
        )

    def nearest_strike(self, expiry: date, target: float, right: str) -> float | None:
        candidates = self.strikes(expiry, right)
        if not candidates:
            return None
        return min(candidates, key=lambda strike: (abs(strike - target), strike))

    def atm_strike(self, expiry: date) -> float | None:
        """The strike nearest the underlying that has both a call and a put quoted."""
        if self.spot is None:
            return None
        both = set(self.strikes(expiry, "CE")) & set(self.strikes(expiry, "PE"))
        if not both:
            return None
        return min(both, key=lambda strike: (abs(strike - self.spot), strike))

    def expiry_at_least(self, days: int) -> date | None:
        """The nearest expiry at least ``days`` calendar days away."""
        for expiry in self.expiries:
            if (expiry - self.date).days >= days:
                return expiry
        return None

    def is_monthly(self, expiry: date) -> bool:
        """Whether ``expiry`` is its month's monthly expiry, the last one of the month.

        NSE lists monthly contracts months ahead, so when the chain lists any expiry
        in a later month, the last listed expiry of a month is its monthly, even when
        a holiday has moved it earlier (NIFTY's November 2026 monthly fell on Monday
        23 November, a week before the month ended). A chain that lists nothing past
        this month falls back to weekly spacing: an expiry with no week-later expiry
        in the same month is the monthly.
        """
        month = (expiry.year, expiry.month)
        if any(e > expiry and (e.year, e.month) == month for e in self.expiries):
            return False
        if any((e.year, e.month) > month for e in self.expiries):
            return True
        return (expiry + timedelta(days=7)).month != expiry.month

    def contract(self, expiry: date, strike: float, right: str) -> Contract:
        return Contract(self.symbol, expiry, float(strike), right)

    def _quote(self, contract: Contract):
        return self._quotes.get((contract.expiry, float(contract.strike), contract.right))

    def _intrinsic(self, contract: Contract) -> float | None:
        return contract.intrinsic(self.spot) if self.spot is not None else None

    def _implied_spot(self) -> float | None:
        """Put-call parity at the strike where call and put are closest in price.

        Legacy bhavcopies carry no underlying price. On an expiry day it is in the
        expiring options' settlement column. Otherwise, with rates ignored over a
        few days, C - P = S - K, so S = K + C - P.
        """
        # On expiry day the expiring contracts' settlement column holds the underlying's
        # final settlement value (so in UDiFF files; assumed the same in legacy ones).
        expiring = [q[1] for k, q in self._quotes.items() if k[0] == self.date and q[1] > 0]
        if expiring:
            return float(np.median(expiring))
        later = [e for e in self.expiries if e > self.date]
        if not later:
            return None
        expiry = later[0]
        pairs = []
        for e, strike, right in self._quotes:
            if e != expiry or right != "CE":
                continue
            call = self._settled_price((e, strike, "CE"))
            put = self._settled_price((e, strike, "PE"))
            if call and put:
                pairs.append((abs(call - put), strike + call - put))
        return min(pairs)[1] if pairs else None

    def _settled_price(self, key: tuple[date, float, str]) -> float | None:
        quote = self._quotes.get(key)
        if quote is None:
            return None
        close, settle, _ = quote
        return float(settle) if settle > 0 else (float(close) if close > 0 else None)


class Market:
    """Daily option chains for one underlying, from a table in :data:`teji.bhavcopy.COLUMNS`."""

    def __init__(self, frame: pd.DataFrame, symbol: str, lot_size: int | None = None):
        options = frame[(frame["symbol"] == symbol) & (frame["kind"] == "OPT")]
        if options.empty:
            raise ValueError(f"no {symbol} options in the data")
        self.symbol = symbol
        self._lot_size = lot_size
        self._days = {day: chain for day, chain in options.groupby("date", sort=True)}
        self.dates: list[date] = sorted(self._days)
        if lot_size is None and np.isnan(options["lot_size"].to_numpy(dtype=float)).all():
            raise ValueError(
                "this data has no lot sizes (legacy bhavcopies don't); pass lot_size explicitly"
            )

    def day(self, day: date) -> DayView:
        return DayView(self.symbol, day, self._days[day], self._lot_size)
