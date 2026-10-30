"""The synthetic market is only useful if its prices obey the rules real ones do."""

import numpy as np
import pytest

from teji import synthetic


@pytest.fixture(scope="module")
def frame():
    return synthetic.market(days=40, seed=7)


def test_same_seed_same_market(frame):
    again = synthetic.market(days=40, seed=7)
    assert frame.equals(again)


def test_expiry_day_rows_follow_nse_conventions(frame):
    expiring = frame[frame["date"] == frame["expiry"]]
    assert not expiring.empty
    spot, strike = expiring["underlying"], expiring["strike"]
    intrinsic = np.where(
        expiring["right"] == "CE", (spot - strike).clip(lower=0), (strike - spot).clip(lower=0)
    )
    # As in NSE's bhavcopy, the settlement column holds the underlying's final settlement
    # value, while the last trade is near intrinsic value.
    assert np.allclose(expiring["settle"], spot)
    assert np.allclose(expiring["close"], np.maximum(0.05, intrinsic), atol=0.05)


def test_put_call_parity_holds_before_expiry(frame):
    live = frame[(frame["date"] < frame["expiry"])]
    calls = live[live["right"] == "CE"].set_index(["date", "expiry", "strike"])["settle"]
    puts = live[live["right"] == "PE"].set_index(["date", "expiry", "strike"])["settle"]
    spot = live[live["right"] == "CE"].set_index(["date", "expiry", "strike"])["underlying"]
    strikes = calls.index.get_level_values("strike")
    gap = (calls - puts) - (spot - strikes)
    # Prices are rounded to the tick, and floored at one tick, so allow a little room.
    near_the_money = (abs(spot - strikes) / spot) < 0.03
    assert np.abs(gap[near_the_money]).max() <= 0.1


def test_prices_are_on_the_tick(frame):
    live = frame[frame["date"] < frame["expiry"]]
    assert np.allclose(np.round(live["settle"] / 0.05) * 0.05, live["settle"])
    assert (live["settle"] >= 0.05).all()


def test_black_scholes_known_value():
    # At the money, one year, 20% vol, zero rates: call = S * (2N(0.1) - 1) = 7.9656% of S.
    price = synthetic.black_scholes(100.0, 100.0, 1.0, 0.2, "CE")
    assert price == pytest.approx(7.9656, abs=1e-3)
