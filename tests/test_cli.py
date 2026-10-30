"""End-to-end runs of the command line."""

import json

import pytest

from teji import synthetic
from teji.cli import main


def run(capsys, *argv):
    code = main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_charges_command(capsys):
    code, out, _ = run(capsys, "charges", "option", "sell", 100, 75, "--date", "2026-10-30")
    assert code == 0
    assert "Securities transaction tax" in out and "₹11.25" in out
    assert out.strip().endswith("₹38.00")


def test_charges_refuses_unknown_dates(capsys):
    code, _, err = run(capsys, "charges", "option", "sell", 100, 75, "--date", "2023-01-02")
    assert code == 1 and "no charge schedule" in err


def test_demo_writes_a_report(tmp_path, capsys):
    report = tmp_path / "demo.html"
    code, out, _ = run(capsys, "demo", "iron-condor", "--days", 60, "--report", report)
    assert code == 0
    assert "Synthetic market" in out and "iron condor" in out
    html = report.read_text(encoding="utf-8")
    assert "Where the charges went" in html and "data:image/png;base64," in html
    assert "SYNTHETIC" in html


def test_run_reads_bhavcopies_end_to_end(tmp_path, capsys):
    frame = synthetic.market(days=30, seed=2)
    synthetic.write_bhavcopies(frame, tmp_path / "data")
    days = sorted(frame["date"].unique())
    code, out, _ = run(
        capsys,
        "run",
        "short-strangle",
        "--data",
        tmp_path / "data",
        "--from",
        days[0],
        "--to",
        days[-1],
        "--otm",
        1.5,
        "--json",
    )
    assert code == 0
    summary = json.loads(out)
    assert summary["trading_days"] == 30
    assert summary["gross_pnl"] == pytest.approx(summary["net_pnl"] + summary["charges"])


def test_run_without_data_explains_how_to_get_it(tmp_path, capsys):
    code, _, err = run(
        capsys,
        "run",
        "short-straddle",
        "--data",
        tmp_path / "nothing",
        "--from",
        "2026-01-01",
        "--to",
        "2026-02-01",
    )
    assert code == 1 and "teji fetch" in err


def test_bad_date_is_rejected(capsys):
    with pytest.raises(SystemExit):
        main(["run", "short-straddle", "--from", "yesterday", "--to", "2026-01-01"])
