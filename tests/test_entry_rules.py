"""Entry rules: weekdays, weekly or monthly expiries, and days to expiry."""

from datetime import date

import pandas as pd
import pytest
from conftest import chain

from teji import synthetic
from teji.cli import main
from teji.engine import run_backtest
from teji.market import Market
from teji.strategies import ShortStraddle, ShortStrangle


def listing(day, expiries):
    """One day's chain listing a 100-strike call and put on each of ``expiries``."""
    quotes = {(100, "CE"): 3.0, (100, "PE"): 3.0}
    frame = pd.concat([chain(day, 100.0, quotes, expiry=e) for e in expiries], ignore_index=True)
    return Market(frame, "TEST").day(day)


def test_a_holiday_shifted_monthly_is_still_the_monthly():
    # NIFTY, November 2026: Guru Nanak Jayanti on Tuesday 24 November moved the
    # monthly to Monday 23 November, and 30 November is still in November, so
    # "no expiry a week later in the same month" would call it a weekly.
    view = listing(
        date(2026, 11, 16),
        [date(2026, 11, 17), date(2026, 11, 23), date(2026, 12, 1), date(2026, 12, 29)],
    )
    assert [view.is_monthly(e) for e in view.expiries] == [False, True, False, True]


def test_a_short_listing_falls_back_to_weekly_spacing():
    # Four weekly Tuesdays and nothing past February, as the synthetic market lists.
    view = listing(
        date(2025, 1, 20),
        [date(2025, 1, 21), date(2025, 1, 28), date(2025, 2, 4), date(2025, 2, 11)],
    )
    assert [view.is_monthly(e) for e in view.expiries] == [False, True, False, False]


@pytest.fixture(scope="module")
def year():
    return Market(synthetic.market(days=250, seed=3), "NIFTY")


def entries(result):
    """(trade date, expiry) of each cycle's opening fills."""
    opened = {cycle.opened for cycle in result.cycles}
    return {(f.date, f.contract.expiry) for f in result.fills if f.date in opened}


def test_weekday_rule_only_enters_on_those_days(year):
    result = run_backtest(year, ShortStraddle(weekdays={0, 3}))
    assert len(result.cycles) > 40
    assert {day.weekday() for day, _ in entries(result)} == {0, 3}


def test_monthly_rule_only_trades_each_months_last_expiry(year):
    result = run_backtest(year, ShortStrangle(otm=0.015, expiry="monthly", min_days=7))
    expiries = {expiry for _, expiry in entries(result)}
    # The synthetic market has no holidays, so each monthly is the month's last Tuesday.
    assert len(expiries) >= 10
    assert all(_last_tuesday(e.year, e.month) == e for e in expiries)
    assert all((expiry - day).days >= 7 for day, expiry in entries(result))


def test_weekly_rule_never_trades_a_monthly(year):
    result = run_backtest(year, ShortStraddle(expiry="weekly"))
    expiries = {expiry for _, expiry in entries(result)}
    assert len(expiries) > 30
    assert not any(_last_tuesday(e.year, e.month) == e for e in expiries)


def test_max_days_keeps_entries_inside_the_window(year):
    result = run_backtest(year, ShortStraddle(min_days=3, max_days=5))
    gaps = {(expiry - day).days for day, expiry in entries(result)}
    assert len(result.cycles) > 40
    assert gaps <= {3, 4, 5}
    # Tuesday expiries 3 to 5 days out are only reachable from Thursday and Friday.
    assert {day.weekday() for day, _ in entries(result)} <= {3, 4}


def test_default_rules_match_the_old_nearest_expiry_choice(year):
    strategy = ShortStraddle()
    for day in year.dates:
        view = year.day(day)
        assert strategy.choose_expiry(view) == view.expiry_at_least(1)


@pytest.mark.parametrize(
    "options",
    [
        {"min_days": 10, "max_days": 5},
        {"expiry": "quarterly"},
        {"weekdays": {5}},
        {"weekdays": set()},
    ],
)
def test_impossible_rules_are_refused(options):
    with pytest.raises(ValueError):
        ShortStraddle(**options)


def test_describe_names_the_rules():
    strategy = ShortStraddle(expiry="monthly", min_days=20, max_days=35, weekdays={3, 0})
    assert strategy.describe() == (
        "short straddle (1 lot, monthly expiries, 20-35 days to expiry, enter Mon/Thu)"
    )
    assert ShortStraddle().describe() == "short straddle (1 lot)"


def test_cli_flags_reach_the_strategy(capsys):
    code = main(
        ["demo", "--days", "60", "--weekday", "mon,Thursday", "--expiry", "weekly", "--json"]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "weekly expiries, enter Mon/Thu" in out


def test_cli_rejects_a_weekend_day():
    with pytest.raises(SystemExit):
        main(["demo", "--weekday", "sat"])


def test_cli_reports_an_inverted_window(capsys):
    assert main(["demo", "--days", "20", "--min-days", "9", "--max-days", "2"]) == 1
    assert "max_days (2) is below min_days (9)" in capsys.readouterr().err


def _last_tuesday(year, month):
    day = date(year + month // 12, month % 12 + 1, 1)  # first of next month
    day = day.fromordinal(day.toordinal() - 1)
    while day.weekday() != 1:
        day = day.fromordinal(day.toordinal() - 1)
    return day
