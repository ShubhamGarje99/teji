"""Ready-made multi-leg option strategies that sell premium expiry after expiry.

Each one opens a position on the nearest expiry at least ``min_days`` away
whenever it is flat, and holds it to expiry. Entry rules narrow that down: only
on some weekdays, only weekly or only monthly expiries, and at most
``max_days`` to expiry. A day that fails a rule is skipped, not moved, so a
Monday-only strategy waits a week when Monday is a holiday. It can exit early at a day's close
if the cost of buying the position back reaches a stop-loss or profit target,
measured against the credit taken in. Checks happen once a day on closing
prices, so a real intraday stop would usually fill earlier, and differently.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from teji.engine import Context
from teji.market import Contract, DayView

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri")
"""Trading weekdays by number, as :meth:`datetime.date.weekday` counts them."""

EXPIRY_TYPES = ("any", "weekly", "monthly")


class ExpiryCycle:
    """Base class: subclasses say which legs to open, as (contract, lots) with sells negative."""

    name = "expiry cycle"

    def __init__(
        self,
        lots: int = 1,
        min_days: int = 1,
        stop_loss: float | None = None,
        profit_target: float | None = None,
        max_days: int | None = None,
        weekdays: Iterable[int] | None = None,
        expiry: str = "any",
    ):
        if lots < 1:
            raise ValueError("lots must be at least 1")
        if min_days < 0:
            raise ValueError("min_days can't be negative")
        if max_days is not None and max_days < min_days:
            raise ValueError(f"max_days ({max_days}) is below min_days ({min_days})")
        if expiry not in EXPIRY_TYPES:
            raise ValueError(f"expiry must be one of {', '.join(EXPIRY_TYPES)}, not {expiry!r}")
        if weekdays is not None:
            weekdays = frozenset(weekdays)
            if not weekdays or not weekdays <= set(range(len(WEEKDAYS))):
                raise ValueError("weekdays must be trading days, 0 (Monday) to 4 (Friday)")
        self.lots = lots
        self.min_days = min_days
        self.max_days = max_days
        """Enter only if the chosen expiry is at most this many calendar days away."""
        self.weekdays = weekdays
        """Enter only on these weekdays (0 is Monday); ``None`` means any day."""
        self.expiry = expiry
        """Trade ``"any"`` expiry, only ``"weekly"`` ones, or only each month's ``"monthly"``."""
        self.stop_loss = stop_loss
        """Exit when the cost to close reaches credit x (1 + stop_loss); 1.0 means a 100% loss."""
        self.profit_target = profit_target
        """Exit when the cost to close falls to credit x (1 - profit_target); 0.5 keeps half."""
        self._credit: float | None = None

    def legs(self, view: DayView, expiry: date) -> list[tuple[Contract, int]] | None:
        raise NotImplementedError

    def describe(self) -> str:
        rules = [f"{self.lots} lot{'s' if self.lots > 1 else ''}"]
        if self.expiry != "any":
            rules.append(f"{self.expiry} expiries")
        if self.max_days is not None:
            rules.append(f"{self.min_days}-{self.max_days} days to expiry")
        elif self.min_days != 1:
            rules.append(f"at least {self.min_days} days to expiry")
        if self.weekdays is not None:
            days = "/".join(WEEKDAYS[d].title() for d in sorted(self.weekdays))
            rules.append(f"enter {days}")
        if self.stop_loss is not None:
            rules.append(f"stop at {self.stop_loss:.0%} of credit")
        if self.profit_target is not None:
            rules.append(f"take profit at {self.profit_target:.0%} of credit")
        return f"{self.name} ({', '.join(rules)})"

    def on_day(self, ctx: Context) -> None:
        if ctx.positions:
            self._check_exits(ctx)
            return
        if self.weekdays is not None and ctx.date.weekday() not in self.weekdays:
            return
        expiry = self.choose_expiry(ctx.view)
        if expiry is None:
            return
        legs = self.legs(ctx.view, expiry)
        if not legs or any(ctx.view.price(contract) is None for contract, _ in legs):
            ctx.warn(f"skipped entry: no complete set of quoted legs for {expiry}")
            return
        for contract, lots in legs:
            if lots > 0:
                ctx.buy(contract, lots * self.lots)
            else:
                ctx.sell(contract, -lots * self.lots)
        value = ctx.position_value()
        self._credit = -value if value is not None else None

    def choose_expiry(self, view: DayView) -> date | None:
        """The nearest expiry of the wanted type at least ``min_days`` away.

        ``None`` if there is none, or if it is more than ``max_days`` away.
        """
        for expiry in view.expiries:
            days = (expiry - view.date).days
            if days < self.min_days:
                continue
            if self.expiry != "any" and view.is_monthly(expiry) != (self.expiry == "monthly"):
                continue
            if self.max_days is not None and days > self.max_days:
                return None
            return expiry
        return None

    def _check_exits(self, ctx: Context) -> None:
        if not self._credit or self._credit <= 0:
            return
        value = ctx.position_value()
        if value is None:
            return
        cost_to_close = -value
        if self.stop_loss is not None and cost_to_close >= self._credit * (1 + self.stop_loss):
            ctx.close_all("stop loss")
        elif self.profit_target is not None and cost_to_close <= self._credit * (
            1 - self.profit_target
        ):
            ctx.close_all("profit target")


class ShortStraddle(ExpiryCycle):
    """Sell the at-the-money call and put."""

    name = "short straddle"

    def legs(self, view, expiry):
        strike = view.atm_strike(expiry)
        if strike is None:
            return None
        return [
            (view.contract(expiry, strike, "CE"), -1),
            (view.contract(expiry, strike, "PE"), -1),
        ]


class ShortStrangle(ExpiryCycle):
    """Sell a call and a put each ``otm`` (a fraction) away from the underlying."""

    name = "short strangle"

    def __init__(self, otm: float = 0.02, **options):
        super().__init__(**options)
        self.otm = otm

    def describe(self):
        return super().describe().replace(self.name, f"{self.name} {self.otm:.1%} out of the money")

    def legs(self, view, expiry):
        if view.spot is None:
            return None
        call = view.nearest_strike(expiry, view.spot * (1 + self.otm), "CE")
        put = view.nearest_strike(expiry, view.spot * (1 - self.otm), "PE")
        if call is None or put is None:
            return None
        return [(view.contract(expiry, call, "CE"), -1), (view.contract(expiry, put, "PE"), -1)]


class IronCondor(ExpiryCycle):
    """A short strangle with bought wings ``wing`` further out, which caps the loss."""

    name = "iron condor"

    def __init__(self, otm: float = 0.02, wing: float = 0.02, **options):
        super().__init__(**options)
        self.otm = otm
        self.wing = wing

    def describe(self):
        label = f"{self.name} {self.otm:.1%} out, {self.wing:.1%} wings"
        return super().describe().replace(self.name, label)

    def legs(self, view, expiry):
        if view.spot is None:
            return None
        short_call = view.nearest_strike(expiry, view.spot * (1 + self.otm), "CE")
        short_put = view.nearest_strike(expiry, view.spot * (1 - self.otm), "PE")
        if short_call is None or short_put is None:
            return None
        long_call = _beyond(view, expiry, "CE", short_call, view.spot * (1 + self.otm + self.wing))
        long_put = _beyond(view, expiry, "PE", short_put, view.spot * (1 - self.otm - self.wing))
        if long_call is None or long_put is None:
            return None
        return [
            (view.contract(expiry, short_call, "CE"), -1),
            (view.contract(expiry, short_put, "PE"), -1),
            (view.contract(expiry, long_call, "CE"), 1),
            (view.contract(expiry, long_put, "PE"), 1),
        ]


def _beyond(view: DayView, expiry: date, right: str, short: float, target: float) -> float | None:
    """The quoted strike nearest ``target`` that is strictly further out than ``short``."""
    outside = [
        strike
        for strike in view.strikes(expiry, right)
        if (strike > short if right == "CE" else strike < short)
    ]
    if not outside:
        return None
    return min(outside, key=lambda strike: (abs(strike - target), strike))


#: Strategies by the name used on the command line.
STRATEGIES = {
    "short-straddle": ShortStraddle,
    "short-strangle": ShortStrangle,
    "iron-condor": IronCondor,
}
