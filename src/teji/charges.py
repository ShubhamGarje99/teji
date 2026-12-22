"""Indian statutory and exchange charges on NSE equity-derivative trades, by date.

These rates change, and a backtest that applies today's rates to last year's
trades (or the reverse) misstates its costs:

* STT on options rose from 0.10% to 0.15% of premium, and on futures from 0.02%
  to 0.05%, on 1 April 2026 (Finance Act 2026). It had last risen on
  1 October 2024 (Finance (No. 2) Act 2024).
* On 1 March 2026 NSE folded its Investor Protection Fund (IPFT) levy into its
  transaction charge: options went from 0.03503% to 0.03553% of premium.

Every rate is stored with the date it took effect, and :func:`rates_on` picks
the schedule in force on the trade date. Dates before the first schedule raise
:class:`UnsupportedDate` instead of silently using the wrong rates.

Sources, checked 30 October 2026 and again on 22 December 2026 (no changes):

* NSE, "Securities Transaction Tax" (equity derivatives), table of rates
  w.e.f. 1 April 2026 and up to 31 March 2026 (page last updated 1 April 2026).
* Upstox and Zerodha published charge schedules, for NSE transaction charges
  "from 1st October 2024 to 28 February 2026" and "from 1st March 2026", IPFT,
  the SEBI turnover fee, stamp duty and GST.

Contract notes round each line to the paisa or rupee; these functions keep full
precision so that totals over many trades are not distorted by rounding.
"""

from __future__ import annotations

from dataclasses import astuple, dataclass, fields, replace
from datetime import date
from typing import Literal

Instrument = Literal["option", "future"]
Side = Literal["buy", "sell"]


class UnsupportedDate(ValueError):
    """No charge schedule is known for the requested date."""


@dataclass(frozen=True)
class StatutoryRates:
    """Rates in force from ``effective_from``, as fractions of value (0.001 is 0.1%)."""

    effective_from: date
    stt_option_sell: float
    """STT on the premium of an option sale, paid by the seller."""
    stt_option_exercise: float
    """STT on the intrinsic value of an exercised option, paid by its holder."""
    stt_future_sell: float
    """STT on the traded value of a futures sale, paid by the seller."""
    exchange_option: float
    """NSE transaction charge on option premium turnover."""
    exchange_future: float
    """NSE transaction charge on futures turnover."""
    ipft_option: float
    """NSE Investor Protection Fund Trust levy on option premium turnover."""
    ipft_future: float
    """NSE Investor Protection Fund Trust levy on futures turnover."""
    sebi_fee: float
    """SEBI turnover fee, ₹10 per crore."""
    stamp_option_buy: float
    """Stamp duty on the premium of an option purchase."""
    stamp_future_buy: float
    """Stamp duty on the value of a futures purchase."""
    gst: float
    """GST on brokerage, exchange transaction charges, IPFT and the SEBI fee."""
    basis: str
    """What changed on ``effective_from``."""


_OCT_2024 = StatutoryRates(
    effective_from=date(2024, 10, 1),
    stt_option_sell=0.001,
    stt_option_exercise=0.00125,
    stt_future_sell=0.0002,
    exchange_option=0.0003503,
    exchange_future=0.0000173,
    ipft_option=0.000005,  # ₹0.50 per lakh of premium
    ipft_future=0.000001,  # ₹0.10 per lakh
    sebi_fee=0.000001,  # ₹10 per crore
    stamp_option_buy=0.00003,
    stamp_future_buy=0.00002,
    gst=0.18,
    basis="Finance (No. 2) Act 2024 STT; NSE uniform transaction charges",
)
_MAR_2026 = replace(
    _OCT_2024,
    effective_from=date(2026, 3, 1),
    exchange_option=0.0003553,
    exchange_future=0.0000183,
    ipft_option=1e-9,  # ₹0.01 per crore
    ipft_future=1e-9,
    basis="NSE folds the IPFT levy into its transaction charges",
)
_APR_2026 = replace(
    _MAR_2026,
    effective_from=date(2026, 4, 1),
    stt_option_sell=0.0015,
    stt_option_exercise=0.0015,
    stt_future_sell=0.0005,
    basis="Finance Act 2026 STT",
)

#: Every known schedule, oldest first.
RATE_SCHEDULE: tuple[StatutoryRates, ...] = (_OCT_2024, _MAR_2026, _APR_2026)


def rates_on(day: date) -> StatutoryRates:
    """The schedule in force on ``day``."""
    applicable = [rates for rates in RATE_SCHEDULE if rates.effective_from <= day]
    if not applicable:
        raise UnsupportedDate(
            f"teji has no charge schedule before {RATE_SCHEDULE[0].effective_from:%d %b %Y}; "
            f"trades on {day:%d %b %Y} would be costed at the wrong rates"
        )
    return applicable[-1]


@dataclass(frozen=True)
class Broker:
    """A broker's fees. Statutory charges are the same at every broker; brokerage is not."""

    name: str
    option_per_order: float
    """Flat brokerage per executed option order, in rupees."""
    future_rate: float
    """Futures brokerage as a fraction of order value..."""
    future_cap: float
    """...capped at this many rupees per executed order."""
    on_exercise: bool = True
    """Charge one order's brokerage when an in-the-money option is exercised or assigned."""

    def brokerage(self, instrument: Instrument, value: float) -> float:
        if instrument == "option":
            return self.option_per_order
        return min(self.future_cap, self.future_rate * value)


#: Discount-broker fee schedules as published on 30 October 2026 (unchanged on 22 December 2026).
BROKERS: dict[str, Broker] = {
    "zerodha": Broker("zerodha", option_per_order=20.0, future_rate=0.0003, future_cap=20.0),
    "upstox": Broker("upstox", option_per_order=20.0, future_rate=0.0005, future_cap=20.0),
    "none": Broker(
        "none", option_per_order=0.0, future_rate=0.0, future_cap=0.0, on_exercise=False
    ),
}


@dataclass(frozen=True)
class Charges:
    """Costs of one or more trades, in rupees, by line item."""

    brokerage: float = 0.0
    stt: float = 0.0
    exchange: float = 0.0
    ipft: float = 0.0
    sebi: float = 0.0
    stamp: float = 0.0
    gst: float = 0.0

    @property
    def total(self) -> float:
        return sum(astuple(self))

    def __add__(self, other: Charges) -> Charges:
        return Charges(*(a + b for a, b in zip(astuple(self), astuple(other), strict=True)))

    def as_dict(self) -> dict[str, float]:
        return {f.name: getattr(self, f.name) for f in fields(self)} | {"total": self.total}


def trade_charges(
    day: date,
    instrument: Instrument,
    side: Side,
    price: float,
    quantity: int,
    broker: Broker,
) -> Charges:
    """Charges on one executed order of ``quantity`` units at ``price`` on ``day``.

    For options ``price`` is the premium; for futures it is the futures price.
    """
    if instrument not in ("option", "future"):
        raise ValueError(f"instrument must be 'option' or 'future', got {instrument!r}")
    if side not in ("buy", "sell"):
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    if price < 0 or quantity <= 0:
        raise ValueError(f"need price >= 0 and quantity > 0, got {price} and {quantity}")
    rates = rates_on(day)
    value = price * quantity
    option = instrument == "option"
    brokerage = broker.brokerage(instrument, value)
    if side == "sell":
        stt = value * (rates.stt_option_sell if option else rates.stt_future_sell)
        stamp = 0.0
    else:
        stt = 0.0
        stamp = value * (rates.stamp_option_buy if option else rates.stamp_future_buy)
    exchange = value * (rates.exchange_option if option else rates.exchange_future)
    ipft = value * (rates.ipft_option if option else rates.ipft_future)
    sebi = value * rates.sebi_fee
    gst = rates.gst * (brokerage + exchange + ipft + sebi)
    return Charges(brokerage, stt, exchange, ipft, sebi, stamp, gst)


def exercise_charges(
    day: date,
    intrinsic: float,
    quantity: int,
    holder: bool,
    broker: Broker,
) -> Charges:
    """Charges when an option expires in the money and is settled at ``intrinsic`` per unit.

    The holder (the buyer of the option) pays STT on the intrinsic value. The
    writer pays none. Both may pay brokerage, depending on the broker.
    Options that expire out of the money cost nothing.
    """
    if intrinsic <= 0:
        return Charges()
    rates = rates_on(day)
    stt = rates.stt_option_exercise * intrinsic * quantity if holder else 0.0
    brokerage = broker.option_per_order if broker.on_exercise else 0.0
    return Charges(brokerage=brokerage, stt=stt, gst=rates.gst * brokerage)
