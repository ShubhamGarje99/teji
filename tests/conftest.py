from datetime import date

import pandas as pd
import pytest

from teji.bhavcopy import COLUMNS

MON, TUE, WED = date(2026, 10, 26), date(2026, 10, 27), date(2026, 10, 28)


def chain(day, spot, quotes, expiry=WED, lot=50, symbol="TEST"):
    """A day's option chain from {(strike, right): price}, in bhavcopy columns.

    On expiry day the settlement column holds the underlying, as in NSE's files.
    """
    rows = [
        {
            "date": day,
            "symbol": symbol,
            "kind": "OPT",
            "index": True,
            "expiry": expiry,
            "strike": float(strike),
            "right": right,
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "settle": spot if day == expiry else price,
            "underlying": spot,
            "lot_size": float(lot),
            "open_interest": 1000.0,
            "contracts": 100.0,
        }
        for (strike, right), price in quotes.items()
    ]
    return pd.DataFrame(rows, columns=COLUMNS)


@pytest.fixture
def three_days():
    """Three days of a 100-strike straddle that expires on the third, with the index at 102."""
    return pd.concat(
        [
            chain(MON, 100.0, {(100, "CE"): 4.0, (100, "PE"): 3.0}),
            chain(TUE, 100.5, {(100, "CE"): 3.0, (100, "PE"): 3.5}),
            chain(WED, 102.0, {(100, "CE"): 2.0, (100, "PE"): 0.0}),
        ],
        ignore_index=True,
    )
