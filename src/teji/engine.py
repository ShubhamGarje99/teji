"""The backtest loop: fills, expiry settlement, marking to market and the cost of every trade.

Each trading day, in order:

1. The strategy sees that day's option chain and places orders. They fill at
   the day's close, moved against the strategy by the slippage allowance and
   rounded to NSE's ₹0.05 tick, and every fill is charged in full.
2. Positions expiring that day are settled at their intrinsic value against
   the underlying's close. In-the-money holders pay STT on that value.
3. What's left is marked at NSE's settlement prices, and equity is recorded.

Margin is not modelled: the capital figure is only the base for returns.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from teji.charges import BROKERS, Broker, Charges, exercise_charges, trade_charges
from teji.market import Contract, DayView, Market

TICK = 0.05


class BacktestError(RuntimeError):
    """The backtest can't continue, for example because a traded contract has no price."""


@dataclass(frozen=True)
class BacktestConfig:
    capital: float = 500_000.0
    """The base for returns. teji doesn't model margin, so this is not a margin check."""
    slippage: float = 0.0025
    """Fraction of the premium lost to the bid-ask spread on each fill, at least one ₹0.05 tick.
    Zero fills at exactly the close."""
    broker: Broker = BROKERS["zerodha"]


@dataclass(frozen=True)
class Fill:
    date: date
    contract: Contract
    quantity: int
    """Units bought (positive) or sold (negative)."""
    price: float
    charges: Charges
    reason: str


@dataclass(frozen=True)
class Settlement:
    date: date
    contract: Contract
    quantity: int
    """Units held at expiry: positive if long, negative if short."""
    intrinsic: float
    charges: Charges


@dataclass(frozen=True)
class Cycle:
    """A round trip: from opening a position while flat to being flat again."""

    opened: date
    closed: date
    pnl: float
    """Net profit in rupees, after every charge."""
    charges: float
    exit: str
    """How it ended: expiry, or the reason given by the strategy."""


@dataclass
class BacktestResult:
    symbol: str
    strategy: str
    config: BacktestConfig
    equity: pd.Series
    fills: list[Fill]
    settlements: list[Settlement]
    cycles: list[Cycle]
    warnings: list[str]
    open_positions: dict[Contract, int]
    """Positions still held after the last day, valued in the final equity at settlement prices."""

    @property
    def charges(self) -> Charges:
        total = Charges()
        for item in [*self.fills, *self.settlements]:
            total = total + item.charges
        return total


class Context:
    """What a strategy sees and can do on one trading day."""

    def __init__(self, backtest: _Backtest, view: DayView):
        self._backtest = backtest
        self.view = view
        self.date = view.date

    @property
    def positions(self) -> dict[Contract, int]:
        """Open positions in units: positive if long, negative if short."""
        return dict(self._backtest.positions)

    def buy(self, contract: Contract, lots: int, reason: str = "entry") -> Fill:
        return self._backtest.execute(self.view, contract, lots, reason)

    def sell(self, contract: Contract, lots: int, reason: str = "entry") -> Fill:
        return self._backtest.execute(self.view, contract, -lots, reason)

    def close(self, contract: Contract, reason: str) -> Fill:
        quantity = self._backtest.positions[contract]
        return self._backtest.fill(self.view, contract, -quantity, reason)

    def close_all(self, reason: str) -> None:
        for contract in list(self._backtest.positions):
            self.close(contract, reason)

    def position_value(self) -> float | None:
        """Today's value of the open positions at traded prices: longs add, shorts subtract.

        For a short straddle this is minus the cost of buying it back.
        """
        total = 0.0
        for contract, quantity in self._backtest.positions.items():
            price = self.view.price(contract)
            if price is None:
                return None
            total += quantity * price
        return total

    def warn(self, message: str) -> None:
        self._backtest.warn(f"{self.date}: {message}")


class _Backtest:
    def __init__(self, config: BacktestConfig):
        self.config = config
        self.cash = config.capital
        self.positions: dict[Contract, int] = {}
        self.last_mark: dict[Contract, float] = {}
        self.fills: list[Fill] = []
        self.settlements: list[Settlement] = []
        self.cycles: list[Cycle] = []
        self.warnings: list[str] = []
        self._cycle_start: tuple[date, float, float] | None = None
        self._charges_so_far = 0.0

    def lot_size(self, view: DayView, contract: Contract) -> int:
        lot = view.lot_size(contract.expiry)
        if not lot:
            raise BacktestError(f"no lot size for {contract} on {view.date}")
        return lot

    def execute(self, view: DayView, contract: Contract, lots: int, reason: str) -> Fill:
        if lots == 0:
            raise BacktestError("an order needs a non-zero number of lots")
        return self.fill(view, contract, lots * self.lot_size(view, contract), reason)

    def fill(self, view: DayView, contract: Contract, quantity: int, reason: str) -> Fill:
        """Trade ``quantity`` units (negative to sell) at the day's price, net of slippage."""
        quote = view.price(contract)
        if quote is None:
            raise BacktestError(f"no price for {contract} on {view.date}")
        slip = max(TICK, self.config.slippage * quote) if self.config.slippage > 0 else 0.0
        price = quote + slip if quantity > 0 else max(TICK, quote - slip)
        price = round(round(price / TICK) * TICK, 2)
        side = "buy" if quantity > 0 else "sell"
        charges = trade_charges(view.date, "option", side, price, abs(quantity), self.config.broker)
        self._open_cycle(view.date)
        self.cash -= quantity * price + charges.total
        self._charges_so_far += charges.total
        held = self.positions.get(contract, 0) + quantity
        if held:
            self.positions[contract] = held
        else:
            self.positions.pop(contract, None)
        fill = Fill(view.date, contract, quantity, price, charges, reason)
        self.fills.append(fill)
        self._close_cycle_if_flat(view.date, reason)
        return fill

    def settle_expiring(self, view: DayView) -> None:
        for contract in sorted(c for c in self.positions if c.expiry <= view.date):
            if view.spot is None:
                raise BacktestError(f"no underlying price on {view.date} to settle {contract}")
            if contract.expiry < view.date:
                self.warn(f"{contract} expired on a day with no data; settled on {view.date}")
            quantity = self.positions.pop(contract)
            intrinsic = contract.intrinsic(view.spot)
            charges = exercise_charges(
                view.date, intrinsic, abs(quantity), holder=quantity > 0, broker=self.config.broker
            )
            self.cash += quantity * intrinsic - charges.total
            self._charges_so_far += charges.total
            self.settlements.append(Settlement(view.date, contract, quantity, intrinsic, charges))
        self._close_cycle_if_flat(view.date, "expiry")

    def equity(self, view: DayView) -> float:
        value = 0.0
        for contract, quantity in self.positions.items():
            mark = view.mark(contract)
            if mark is None:
                mark = self.last_mark.get(contract)
                if mark is None:
                    raise BacktestError(f"no price yet for {contract} on {view.date}")
                self.warn(f"{contract} had days without a quote; its last price was carried")
            self.last_mark[contract] = mark
            value += quantity * mark
        return self.cash + value

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    def _open_cycle(self, day: date) -> None:
        if not self.positions and self._cycle_start is None:
            self._cycle_start = (day, self.cash, self._charges_so_far)

    def _close_cycle_if_flat(self, day: date, reason: str) -> None:
        if self.positions or self._cycle_start is None:
            return
        opened, cash, charges = self._cycle_start
        self.cycles.append(
            Cycle(opened, day, self.cash - cash, self._charges_so_far - charges, reason)
        )
        self._cycle_start = None


def run_backtest(
    market: Market,
    strategy,
    config: BacktestConfig | None = None,
    start: date | None = None,
    end: date | None = None,
) -> BacktestResult:
    """Run ``strategy`` over every trading day of ``market`` from ``start`` to ``end``."""
    config = config or BacktestConfig()
    backtest = _Backtest(config)
    equity = {}
    for day in market.dates:
        if (start and day < start) or (end and day > end):
            continue
        view = market.day(day)
        strategy.on_day(Context(backtest, view))
        backtest.settle_expiring(view)
        equity[day] = backtest.equity(view)
    if not equity:
        raise BacktestError("no trading days in the requested range")
    if backtest.positions:
        backtest.warn(
            f"{len(backtest.positions)} position(s) still open at the end; "
            "their value is in the final equity at settlement prices"
        )
    return BacktestResult(
        symbol=market.symbol,
        strategy=getattr(strategy, "describe", lambda: type(strategy).__name__)(),
        config=config,
        equity=pd.Series(equity, name="equity"),
        fills=backtest.fills,
        settlements=backtest.settlements,
        cycles=backtest.cycles,
        warnings=backtest.warnings,
        open_positions=dict(backtest.positions),
    )
