"""Reading both NSE bhavcopy formats, and the polite, cached downloader."""

import io
import urllib.error
import zipfile
from datetime import date

import pytest

from teji import bhavcopy, synthetic

UDIFF = """TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,XpryDt,FininstrmActlXpryDt,StrkPric,OptnTp,FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,Rmks,Rsvd1,Rsvd2,Rsvd3,Rsvd4
2026-10-29,2026-10-29,FO,NSE,IDO,1,,NIFTY,,2026-11-03,2026-11-03,25000.00,CE,NIFTY25000CE,120.00,140.50,95.00,118.30,118.30,130.00,25012.40,118.35,150000,2000,7500000,900000000,5000,F1,75,,,,,
2026-10-29,2026-10-29,FO,NSE,IDO,2,,NIFTY,,2026-11-03,2026-11-03,25000.00,PE,NIFTY25000PE,100.00,110.00,90.00,104.10,104.10,96.00,25012.40,104.15,120000,-1000,3750000,400000000,4000,F1,75,,,,,
2026-10-29,2026-10-29,FO,NSE,IDF,3,,NIFTY,,2026-11-24,2026-11-24,,,NIFTY FUT,25080.00,25150.00,25000.00,25110.00,25110.00,25060.00,25012.40,25110.00,9000000,10000,150000,3700000000,9000,F1,75,,,,,
2026-10-29,2026-10-29,FO,NSE,STO,4,,RELIANCE,,2026-11-25,2026-11-24,1500.00,PE,RELIANCE1500PE,20.00,21.00,19.00,20.50,20.50,22.00,1490.00,20.55,5000,0,10000,200000,30,F1,500,,,,,
"""

LEGACY = """INSTRUMENT,SYMBOL,EXPIRY_DT,STRIKE_PR,OPTION_TYP,OPEN,HIGH,LOW,CLOSE,SETTLE_PR,CONTRACTS,VAL_INLAKH,OPEN_INT,CHG_IN_OI,TIMESTAMP,
FUTIDX,NIFTY,25-JUL-2024,0,XX,24400,24450,24300,24420.5,24420.5,120000,0,10000000,5000,05-JUL-2024,
OPTIDX,NIFTY,11-JUL-2024,24300,CE,180,210,150,190.25,190.3,300000,0,2000000,10000,05-JUL-2024,
OPTIDX,NIFTY,11-JUL-2024,24300,PE,90,95,70,80.1,80.15,250000,0,1800000,-5000,05-JUL-2024,
"""


def zipped(name, text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, text)
    return buffer.getvalue()


def test_names_and_paths_for_both_formats():
    assert bhavcopy.file_name(date(2026, 10, 29)) == "BhavCopy_NSE_FO_0_0_0_20261029_F_0000.csv.zip"
    assert bhavcopy.archive_path(date(2026, 10, 29)) == (
        "/content/fo/BhavCopy_NSE_FO_0_0_0_20261029_F_0000.csv.zip"
    )
    assert bhavcopy.file_name(date(2024, 7, 5)) == "fo05JUL2024bhav.csv.zip"
    assert bhavcopy.archive_path(date(2024, 7, 5)) == (
        "/content/historical/DERIVATIVES/2024/JUL/fo05JUL2024bhav.csv.zip"
    )
    for day in (date(2026, 10, 29), date(2024, 7, 5), date(2023, 1, 2)):
        assert bhavcopy.date_from_name(bhavcopy.file_name(day)) == day
    assert bhavcopy.date_from_name("notes.csv") is None


def test_read_udiff():
    frame = bhavcopy.read(zipped("BhavCopy.csv", UDIFF))
    call = frame[(frame["kind"] == "OPT") & (frame["right"] == "CE")].iloc[0]
    assert call["date"] == date(2026, 10, 29)
    assert (call["symbol"], call["strike"], call["expiry"]) == ("NIFTY", 25000.0, date(2026, 11, 3))
    assert (call["close"], call["settle"], call["underlying"]) == (118.30, 118.35, 25012.40)
    assert call["lot_size"] == 75
    assert call["contracts"] == 100000  # 75,00,000 units / 75
    assert bool(call["index"])
    future = frame[frame["kind"] == "FUT"].iloc[0]
    assert future["right"] == "" and future["strike"] != future["strike"]  # NaN strike
    stock_put = frame[frame["symbol"] == "RELIANCE"].iloc[0]
    assert not bool(stock_put["index"])
    assert stock_put["expiry"] == date(2026, 11, 24)  # the actual expiry, moved for a holiday


def test_read_legacy():
    frame = bhavcopy.read(LEGACY.encode())
    assert list(frame["kind"]) == ["FUT", "OPT", "OPT"]
    put = frame.iloc[2]
    assert (put["date"], put["expiry"]) == (date(2024, 7, 5), date(2024, 7, 11))
    assert (put["strike"], put["right"], put["settle"], put["contracts"]) == (
        24300.0,
        "PE",
        80.15,
        250000,
    )
    assert put["lot_size"] != put["lot_size"]  # legacy files carry no lot size


def test_unrecognised_file():
    with pytest.raises(ValueError, match="not an NSE F&O bhavcopy"):
        bhavcopy.read(b"a,b\n1,2\n")


def test_load_filters_by_symbol_and_date(tmp_path):
    frame = synthetic.market(days=6, seed=1, strikes_each_side=3, expiries_listed=1)
    synthetic.write_bhavcopies(frame, tmp_path)
    (tmp_path / "readme.txt").write_text("not data")
    days = sorted(frame["date"].unique())
    loaded = bhavcopy.load(tmp_path, start=days[1], end=days[3], symbol="NIFTY")
    assert sorted(loaded["date"].unique()) == days[1:4]
    assert bhavcopy.load(tmp_path, symbol="BANKNIFTY").empty


class FakeNSE:
    """Stands in for urllib's urlopen, answering from a dict of path -> bytes or status code."""

    def __init__(self, answers):
        self.answers = answers
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request.full_url)
        self.user_agents.append(request.get_header("User-agent"))
        for path, answer in self.answers.items():
            if request.full_url.endswith(path):
                if isinstance(answer, int):
                    raise urllib.error.HTTPError(request.full_url, answer, "error", {}, None)
                if isinstance(answer, Exception):
                    raise answer
                return io.BytesIO(answer)
        raise urllib.error.HTTPError(request.full_url, 404, "not found", {}, None)

    user_agents: list


@pytest.fixture(autouse=True)
def _fresh_user_agents():
    FakeNSE.user_agents = []


def test_download_caches_and_says_who_is_asking(tmp_path):
    day = date(2026, 10, 29)
    nse = FakeNSE({bhavcopy.file_name(day): zipped("x.csv", UDIFF)})
    path = bhavcopy.download(day, tmp_path, opener=nse)
    assert path == tmp_path / bhavcopy.file_name(day) and path.exists()
    assert bhavcopy.download(day, tmp_path, opener=nse) == path
    assert len(nse.requests) == 1
    assert "teji" in nse.user_agents[0]  # identifies itself rather than posing as a browser


def test_a_stalled_host_falls_through_to_the_other(tmp_path):
    day = date(2026, 10, 29)
    first = bhavcopy.HOSTS[0] + bhavcopy.archive_path(day)
    nse = FakeNSE(
        {first: TimeoutError("timed out"), bhavcopy.file_name(day): zipped("x.csv", UDIFF)}
    )
    hosts = list(bhavcopy.HOSTS)
    assert bhavcopy.download(day, tmp_path, opener=nse, hosts=hosts) is not None
    assert len(nse.requests) == 2
    assert hosts[0] == bhavcopy.HOSTS[1]  # the host that answered is tried first next time


def test_when_nse_stalls_the_error_explains_the_manual_route(tmp_path):
    day = date(2026, 10, 29)
    nse = FakeNSE({bhavcopy.file_name(day): TimeoutError("timed out")})
    with pytest.raises(ConnectionError, match="Download it in your browser"):
        bhavcopy.download(day, tmp_path, opener=nse)
    assert not list(tmp_path.glob("*.missing"))


def test_holidays_are_remembered(tmp_path):
    nse = FakeNSE({})
    holiday = date(2026, 10, 20)
    assert bhavcopy.download(holiday, tmp_path, opener=nse) is None
    assert len(nse.requests) == 2  # both archive hosts were asked
    assert bhavcopy.download(holiday, tmp_path, opener=nse) is None
    assert len(nse.requests) == 2  # and not asked again


def test_a_future_date_is_not_marked_missing(tmp_path):
    nse = FakeNSE({})
    assert bhavcopy.download(date(2099, 1, 1), tmp_path, opener=nse) is None
    assert not list(tmp_path.glob("*.missing"))


def test_blocked_or_broken_responses_are_errors(tmp_path):
    day = date(2026, 10, 29)
    with pytest.raises(ConnectionError):
        bhavcopy.download(day, tmp_path, opener=FakeNSE({bhavcopy.file_name(day): 403}))
    with pytest.raises(ConnectionError):
        bhavcopy.download(day, tmp_path, opener=FakeNSE({bhavcopy.file_name(day): b"<html>"}))
    assert not (tmp_path / bhavcopy.file_name(day)).exists()


def test_fetch_skips_weekends(tmp_path):
    nse = FakeNSE({})
    bhavcopy.fetch(date(2026, 10, 23), date(2026, 10, 27), tmp_path, pause=0, opener=nse)
    asked = {url.rsplit("_F_", 1)[0][-8:] for url in nse.requests}
    assert asked == {"20261023", "20261026", "20261027"}  # Friday, Monday, Tuesday


def test_a_404_from_one_host_is_a_holiday_even_if_the_other_stalls(tmp_path):
    day = date(2026, 9, 14)  # Ganesh Chaturthi
    stalled = bhavcopy.HOSTS[0] + bhavcopy.archive_path(day)
    nse = FakeNSE({stalled: TimeoutError("timed out")})  # the other host answers 404
    assert bhavcopy.download(day, tmp_path, opener=nse) is None
    assert (tmp_path / "20260914.missing").exists()


def test_fetch_skips_a_failed_day_but_stops_when_nse_refuses(tmp_path):
    good, bad = date(2026, 10, 26), date(2026, 10, 27)
    answers = {bhavcopy.file_name(good): zipped("x.csv", UDIFF), bhavcopy.file_name(bad): 403}
    paths = bhavcopy.fetch(good, bad, tmp_path, pause=0, opener=FakeNSE(answers))
    assert paths == [tmp_path / bhavcopy.file_name(good)]

    refusing = FakeNSE({"zip": 403})
    with pytest.raises(ConnectionError):
        bhavcopy.fetch(date(2026, 10, 19), date(2026, 10, 23), tmp_path, pause=0, opener=refusing)
    assert len(refusing.requests) == 3 * len(bhavcopy.HOSTS)  # gave up after three days
