"""Charges against hand-worked contract notes.

Each expected figure below is worked out by hand from the published rates, so a
wrong rate or a wrong base (premium vs. intrinsic, buy vs. sell) shows up here.
"""

from datetime import date

import pytest

from teji.charges import (
    BROKERS,
    Charges,
    UnsupportedDate,
    exercise_charges,
    rates_on,
    trade_charges,
)

ZERODHA = BROKERS["zerodha"]


def test_sell_one_lot_of_options_after_april_2026():
    # 75 units at ₹100 premium = ₹7,500 of premium turnover.
    c = trade_charges(date(2026, 10, 30), "option", "sell", 100.0, 75, ZERODHA)
    assert c.brokerage == 20.0
    assert c.stt == pytest.approx(11.25)  # 0.15% of 7,500
    assert c.exchange == pytest.approx(2.66475)  # 0.03553%
    assert c.sebi == pytest.approx(0.0075)  # ₹10 per crore
    assert c.stamp == 0.0  # sellers pay no stamp duty
    assert c.gst == pytest.approx(0.18 * (20 + 2.66475 + 0.0075 + 7500e-9))
    # 20 + 11.25 + 2.66475 + 0.0000075 (IPFT) + 0.0075 + 4.08100635 (GST)
    assert c.total == pytest.approx(38.00326385, abs=1e-8)


def test_buy_one_lot_of_options_after_april_2026():
    c = trade_charges(date(2026, 10, 30), "option", "buy", 100.0, 75, ZERODHA)
    assert c.stt == 0.0  # buyers pay no STT on purchase
    assert c.stamp == pytest.approx(0.225)  # 0.003% of 7,500
    # 20 + 2.66475 + 0.0000075 + 0.0075 + 0.225 (stamp) + 4.08100635 (GST)
    assert c.total == pytest.approx(26.97826385, abs=1e-8)


def test_sell_before_the_march_2026_ipft_merge():
    c = trade_charges(date(2026, 1, 15), "option", "sell", 100.0, 75, ZERODHA)
    assert c.stt == pytest.approx(7.5)  # 0.10% before April 2026
    assert c.exchange == pytest.approx(2.62725)  # 0.03503%
    assert c.ipft == pytest.approx(0.0375)  # ₹0.50 per lakh
    # The merge moved IPFT into the transaction charge without changing the sum.
    after = trade_charges(date(2026, 3, 2), "option", "sell", 100.0, 75, ZERODHA)
    assert after.exchange + after.ipft == pytest.approx(c.exchange + c.ipft, abs=1e-5)


@pytest.mark.parametrize(
    ("day", "option_stt", "future_stt"),
    [
        (date(2024, 10, 1), 0.001, 0.0002),
        (date(2026, 3, 31), 0.001, 0.0002),
        (date(2026, 4, 1), 0.0015, 0.0005),
    ],
)
def test_stt_changes_on_the_right_day(day, option_stt, future_stt):
    assert rates_on(day).stt_option_sell == option_stt
    assert rates_on(day).stt_future_sell == future_stt


def test_futures_brokerage_is_capped():
    # One lot of 75 at 25,000 = ₹18,75,000; 0.03% would be ₹562.50, capped at ₹20.
    c = trade_charges(date(2026, 10, 30), "future", "sell", 25000.0, 75, ZERODHA)
    assert c.brokerage == 20.0
    assert c.stt == pytest.approx(937.5)  # 0.05%
    assert c.exchange == pytest.approx(34.3125)  # 0.00183%
    small = trade_charges(date(2026, 10, 30), "future", "buy", 100.0, 10, ZERODHA)
    assert small.brokerage == pytest.approx(0.3)  # 0.03% of ₹1,000


def test_exercise_stt_is_paid_by_the_holder_on_intrinsic_value():
    # Long 75 NIFTY 25000 CE settling at 25100: intrinsic ₹100 x 75 = ₹7,500.
    holder = exercise_charges(date(2026, 10, 27), 100.0, 75, holder=True, broker=ZERODHA)
    writer = exercise_charges(date(2026, 10, 27), 100.0, 75, holder=False, broker=ZERODHA)
    assert holder.stt == pytest.approx(11.25)  # 0.15%
    assert writer.stt == 0.0
    assert holder.brokerage == writer.brokerage == 20.0
    before = exercise_charges(date(2026, 3, 31), 100.0, 75, holder=True, broker=ZERODHA)
    assert before.stt == pytest.approx(9.375)  # 0.125%


def test_worthless_expiry_costs_nothing():
    assert exercise_charges(date(2026, 10, 27), 0.0, 75, True, ZERODHA) == Charges()


def test_dates_before_the_first_schedule_are_refused():
    with pytest.raises(UnsupportedDate, match="no charge schedule before 01 Oct 2024"):
        trade_charges(date(2024, 9, 30), "option", "sell", 100.0, 75, ZERODHA)


def test_zero_brokerage_broker():
    c = trade_charges(date(2026, 10, 30), "option", "sell", 100.0, 75, BROKERS["none"])
    assert c.brokerage == 0.0
    assert c.gst == pytest.approx(0.18 * (2.66475 + 0.0075 + 7500e-9))


def test_charges_add_up():
    a = trade_charges(date(2026, 10, 30), "option", "sell", 100.0, 75, ZERODHA)
    b = trade_charges(date(2026, 10, 30), "option", "buy", 50.0, 75, ZERODHA)
    assert (a + b).total == pytest.approx(a.total + b.total)
    assert (a + b).as_dict()["total"] == pytest.approx(a.total + b.total)


@pytest.mark.parametrize(
    ("instrument", "side", "price", "quantity"),
    [
        ("stock", "sell", 1, 1),
        ("option", "short", 1, 1),
        ("option", "sell", -1, 1),
        ("option", "sell", 1, 0),
    ],
)
def test_bad_inputs(instrument, side, price, quantity):
    with pytest.raises(ValueError):
        trade_charges(date(2026, 10, 30), instrument, side, price, quantity, ZERODHA)
