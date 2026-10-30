"""The backtest loop, checked against hand-worked cash flows."""

import pandas as pd
import pytest
from conftest import MON, TUE, WED, chain

from teji import synthetic
from teji.charges import BROKERS, exercise_charges, trade_charges
from teji.engine import BacktestConfig, BacktestError, run_backtest
from teji.market import Contract, Market
from teji.metrics import summarize
from teji.strategies import IronCondor, ShortStraddle, ShortStrangle

EXACT = BacktestConfig(capital=100_000.0, slippage=0.0)
ZERODHA = BROKERS["zerodha"]


def test_short_straddle_to_expiry_matches_hand_worked_cash_flows(three_days):
    result = run_backtest(Market(three_days, "TEST"), ShortStraddle(), EXACT)

    sell_call = trade_charges(MON, "option", "sell", 4.0, 50, ZERODHA)
    sell_put = trade_charges(MON, "option", "sell", 3.0, 50, ZERODHA)
    assigned = exercise_charges(WED, 2.0, 50, holder=False, broker=ZERODHA)
    entry_cost = sell_call.total + sell_put.total

    # Monday: ₹350 of premium in, marked at ₹350 to buy back, so only the charges show.
    assert result.equity[MON] == pytest.approx(100_000 - entry_cost)
    # Tuesday: buy-back cost is 50 x (3.0 + 3.5) = ₹325.
    assert result.equity[TUE] == pytest.approx(100_000 + 350 - 325 - entry_cost)
    # Wednesday: the call settles ₹2 in the money against us; the put expires worthless.
    final = 100_000 + 350 - 2.0 * 50 - entry_cost - assigned.total
    assert result.equity[WED] == pytest.approx(final)

    assert [(f.contract.right, f.quantity, f.price) for f in result.fills] == [
        ("CE", -50, 4.0),
        ("PE", -50, 3.0),
    ]
    (cycle,) = result.cycles
    assert (cycle.opened, cycle.closed, cycle.exit) == (MON, WED, "expiry")
    assert cycle.pnl == pytest.approx(final - 100_000)
    assert result.charges.total == pytest.approx(entry_cost + assigned.total)


def test_stop_loss_closes_at_the_close(three_days):
    spiked = pd.concat(
        [
            three_days[three_days["date"] == MON],
            chain(TUE, 104.0, {(100, "CE"): 8.0, (100, "PE"): 3.0}),
            three_days[three_days["date"] == WED],
        ]
    )
    # Credit ₹7 a unit; buying back at ₹11 is past the 50% stop of ₹10.50.
    result = run_backtest(Market(spiked, "TEST"), ShortStraddle(stop_loss=0.5), EXACT)
    exits = [f for f in result.fills if f.reason == "stop loss"]
    assert [(f.date, f.contract.right, f.quantity, f.price) for f in exits] == [
        (TUE, "CE", 50, 8.0),
        (TUE, "PE", 50, 3.0),
    ]
    assert result.settlements == []
    assert result.cycles[0].exit == "stop loss"
    assert result.cycles[0].pnl == pytest.approx(
        (7.0 - 11.0) * 50 - sum(f.charges.total for f in result.fills[:4])
    )


def test_slippage_moves_fills_against_the_strategy(three_days):
    config = BacktestConfig(capital=100_000.0, slippage=0.01)
    fills = run_backtest(Market(three_days, "TEST"), ShortStraddle(), config).fills
    # 1% of ₹4 is under a tick, so the minimum one-tick slip applies.
    assert [f.price for f in fills] == [3.95, 2.95]


def test_a_day_only_shows_its_own_prices(three_days):
    market = Market(three_days, "TEST")
    monday = market.day(MON)
    assert monday.price(Contract("TEST", WED, 100.0, "CE")) == 4.0
    assert monday.spot == 100.0
    assert monday.price(Contract("TEST", WED, 105.0, "CE")) is None


def test_trading_an_unquoted_contract_fails(three_days):
    class Reckless:
        def on_day(self, ctx):
            ctx.sell(Contract("TEST", WED, 999.0, "CE"), 1)

    with pytest.raises(BacktestError, match="no price"):
        run_backtest(Market(three_days, "TEST"), Reckless(), EXACT)


def test_legacy_data_needs_a_lot_size_and_infers_the_spot(three_days):
    legacy = three_days.assign(lot_size=float("nan"), underlying=float("nan"))
    with pytest.raises(ValueError, match="lot size"):
        Market(legacy, "TEST")
    tuesday = Market(legacy, "TEST", lot_size=50).day(TUE)
    assert tuesday.lot_size(WED) == 50
    assert tuesday.spot == pytest.approx(100 + 3.0 - 3.5)  # K + C - P


@pytest.fixture(scope="module")
def year():
    return Market(synthetic.market(days=250, seed=3), "NIFTY")


def test_iron_condor_loss_is_capped_by_its_wings(year):
    result = run_backtest(year, IronCondor(otm=0.02, wing=0.02))
    for cycle in result.cycles:
        legs = [f for f in result.fills if f.date == cycle.opened]
        calls = sorted(f.contract.strike for f in legs if f.contract.right == "CE")
        puts = sorted(f.contract.strike for f in legs if f.contract.right == "PE")
        widest = max(calls[1] - calls[0], puts[1] - puts[0])
        assert cycle.pnl >= -(widest * 75) - cycle.charges


def test_every_rupee_is_accounted_for(year):
    result = run_backtest(year, ShortStrangle(otm=0.015))
    traded = sum(-f.quantity * f.price - f.charges.total for f in result.fills)
    settled = sum(s.quantity * s.intrinsic - s.charges.total for s in result.settlements)
    last_day = year.day(result.equity.index[-1])
    still_open = sum(q * last_day.mark(c) for c, q in result.open_positions.items())
    assert result.open_positions  # the year ends mid-cycle, so this path is exercised
    assert result.equity.iloc[-1] == pytest.approx(
        result.config.capital + traded + settled + still_open
    )
    summary = summarize(result)
    assert summary["gross_pnl"] == pytest.approx(summary["net_pnl"] + summary["charges"])
    assert summary["cycles"] == len(result.cycles) > 40


def test_more_lots_scale_premium_and_statutory_costs(year):
    one = summarize(
        run_backtest(year, ShortStraddle(lots=1), BacktestConfig(broker=BROKERS["none"]))
    )
    two = summarize(
        run_backtest(year, ShortStraddle(lots=2), BacktestConfig(broker=BROKERS["none"]))
    )
    assert two["gross_pnl"] == pytest.approx(2 * one["gross_pnl"], rel=0.02)
    assert two["charges"] == pytest.approx(2 * one["charges"], rel=0.02)


def test_expiry_day_settlement_column_is_never_used_as_a_price(three_days):
    # NSE puts the underlying (102) in an expiring option's settlement column.
    wednesday = Market(three_days, "TEST").day(WED)
    call, put = Contract("TEST", WED, 100.0, "CE"), Contract("TEST", WED, 100.0, "PE")
    assert wednesday.mark(call) == 2.0 and wednesday.mark(put) == 0.0  # intrinsic, not 102
    assert wednesday.price(put) == 0.0  # untraded worthless option: intrinsic, not 102


def test_legacy_spot_on_expiry_day_comes_from_the_settlement_column(three_days):
    legacy = Market(three_days.assign(underlying=float("nan")), "TEST", lot_size=50)
    assert legacy.day(WED).spot == 102.0
    result = run_backtest(legacy, ShortStraddle(), EXACT)
    assert result.settlements[0].intrinsic in (2.0, 0.0)
