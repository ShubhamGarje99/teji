"""NSE F&O bhavcopy: download, cache and read it as one tidy table.

The bhavcopy is NSE's free end-of-day file of every derivative contract: its
open, high, low, close and settlement prices, open interest and volume. Two
formats exist, and both are read into the same :data:`COLUMNS`:

* **UDiFF "Common Bhavcopy Final"**, from 8 July 2024:
  ``content/fo/BhavCopy_NSE_FO_0_0_0_YYYYMMDD_F_0000.csv.zip``.
  It carries the underlying's price and the lot size on every row.
* **The legacy CSV**, up to 5 July 2024:
  ``content/historical/DERIVATIVES/YYYY/MON/foDDMONYYYYbhav.csv.zip``.
  It has neither, so the lot size must be supplied and the underlying price is
  inferred from put-call parity (see :mod:`teji.market`).

Volume is normalised to contracts. The legacy file counts contracts, while
UDiFF counts units, so UDiFF volume is divided by the lot size.

NSE's data remains NSE's: teji downloads it to a local cache for your own use
and never redistributes it.
"""

from __future__ import annotations

import io
import re
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

#: The normalised columns, in order.
COLUMNS = [
    "date",
    "symbol",
    "kind",
    "index",
    "expiry",
    "strike",
    "right",
    "open",
    "high",
    "low",
    "close",
    "settle",
    "underlying",
    "lot_size",
    "open_interest",
    "contracts",
]

UDIFF_START = date(2024, 7, 8)
REPORTS_PAGE = "https://www.nseindia.com/all-reports-derivatives"
MAX_FAILURES_IN_A_ROW = 3
HOSTS = ("https://nsearchives.nseindia.com", "https://archives.nseindia.com")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; teji/0.1; +https://github.com/ShubhamGarje99/teji)",
    "Accept": "application/zip,*/*",
}

_UDIFF_KIND = {
    "IDO": ("OPT", True),
    "STO": ("OPT", False),
    "IDF": ("FUT", True),
    "STF": ("FUT", False),
}
_LEGACY_KIND = {
    "OPTIDX": ("OPT", True),
    "OPTSTK": ("OPT", False),
    "FUTIDX": ("FUT", True),
    "FUTSTK": ("FUT", False),
}
_MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
_UDIFF_NAME = re.compile(r"BhavCopy_NSE_FO_0_0_0_(\d{8})_F_0000\.csv(?:\.zip)?$", re.IGNORECASE)
_LEGACY_NAME = re.compile(r"fo(\d{2}[A-Za-z]{3}\d{4})bhav\.csv(?:\.zip)?$", re.IGNORECASE)


def file_name(day: date) -> str:
    """The name NSE gives the F&O bhavcopy for ``day``."""
    if day >= UDIFF_START:
        return f"BhavCopy_NSE_FO_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
    return f"fo{day:%d}{_MONTHS[day.month - 1]}{day:%Y}bhav.csv.zip"


def archive_path(day: date) -> str:
    """Where ``day``'s bhavcopy lives on NSE's archive hosts."""
    if day >= UDIFF_START:
        return f"/content/fo/{file_name(day)}"
    return f"/content/historical/DERIVATIVES/{day:%Y}/{_MONTHS[day.month - 1]}/{file_name(day)}"


def date_from_name(name: str) -> date | None:
    """The trade date encoded in a bhavcopy file name, if it is one."""
    if match := _UDIFF_NAME.search(name):
        return datetime.strptime(match.group(1), "%Y%m%d").date()
    if match := _LEGACY_NAME.search(name):
        text = match.group(1).upper()
        return date(int(text[5:]), _MONTHS.index(text[2:5]) + 1, int(text[:2]))
    return None


def download(
    day: date,
    cache_dir: Path,
    opener: Callable = urllib.request.urlopen,
    timeout: float = 30.0,
    hosts: list[str] | None = None,
) -> Path | None:
    """Fetch ``day``'s bhavcopy into ``cache_dir``, or return the cached copy.

    Returns None when NSE has no file for that day, which is how holidays show
    up. Past days without a file are remembered, so they are not asked for again.
    ``hosts`` are tried in order; pass a list to have the host that answered
    moved to the front, so later downloads skip a host that stalls.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / file_name(day)
    marker = cache_dir / f"{day:%Y%m%d}.missing"
    if target.exists():
        return target
    if marker.exists():
        return None
    hosts = hosts if hosts is not None else list(HOSTS)
    errors = []
    for host in list(hosts):
        request = urllib.request.Request(host + archive_path(day), headers=HEADERS)
        try:
            with opener(request, timeout=timeout) as response:
                payload = response.read()
        except urllib.error.HTTPError as error:
            errors.append(error.code)
            continue
        except urllib.error.URLError as error:
            errors.append(str(error.reason))
            continue
        except (TimeoutError, ConnectionError) as error:
            errors.append(f"{type(error).__name__}: {error}")
            continue
        if not zipfile.is_zipfile(io.BytesIO(payload)):
            errors.append("not a zip file")
            continue
        partial = target.with_suffix(".part")
        partial.write_bytes(payload)
        partial.replace(target)
        hosts.insert(0, hosts.pop(hosts.index(host)))
        return target
    statuses = [e for e in errors if isinstance(e, int)]
    if statuses and all(code == 404 for code in statuses):
        # A host that answered says there is no file: a holiday, or no trading that day.
        # Another host stalling doesn't change that answer.
        if day < date.today():
            marker.touch()
        return None
    raise ConnectionError(
        f"NSE did not serve the bhavcopy for {day} ({'; '.join(map(str, errors))}). "
        "NSE often blocks or stalls automated downloads. Download it in your browser from "
        f"{REPORTS_PAGE} (F&O - UDiFF Common Bhavcopy Final), save it in a folder, "
        "and pass that folder to teji run --data"
    )


def fetch(
    start: date,
    end: date,
    cache_dir: Path,
    pause: float = 0.5,
    opener: Callable = urllib.request.urlopen,
    progress: Callable[[str], None] | None = None,
) -> list[Path]:
    """Download every weekday's bhavcopy from ``start`` to ``end`` inclusive.

    Waits ``pause`` seconds between requests so as not to hammer NSE. A day
    that fails is reported and skipped, so a rerun picks it up; three failures
    in a row mean NSE is refusing, and stop the run.
    """
    paths = []
    hosts = list(HOSTS)
    failures = 0
    for day in weekdays(start, end):
        known = (cache_dir / file_name(day)).exists() or (
            cache_dir / f"{day:%Y%m%d}.missing"
        ).exists()
        try:
            path = download(day, cache_dir, opener=opener, hosts=hosts)
        except ConnectionError:
            failures += 1
            if failures >= MAX_FAILURES_IN_A_ROW:
                raise
            if progress:
                progress(f"{day}  failed, will retry on the next run")
            continue
        failures = 0
        if path is not None:
            paths.append(path)
        if progress:
            status = "no file (holiday)" if path is None else ("cached" if known else "downloaded")
            progress(f"{day}  {status}")
        if not known and pause:
            time.sleep(pause)
    return paths


def weekdays(start: date, end: date) -> Iterator[date]:
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def read(source: str | Path | bytes) -> pd.DataFrame:
    """Read one bhavcopy (zip or CSV, either format) into :data:`COLUMNS`."""
    raw = _read_csv(source)
    raw.columns = [str(c).strip() for c in raw.columns]
    if "TckrSymb" in raw.columns:
        return _from_udiff(raw)
    if "INSTRUMENT" in raw.columns:
        return _from_legacy(raw)
    raise ValueError(f"{source!r} is not an NSE F&O bhavcopy (unrecognised columns)")


def load(
    sources: Path | Iterable[Path],
    start: date | None = None,
    end: date | None = None,
    symbol: str | None = None,
    kind: str | None = "OPT",
) -> pd.DataFrame:
    """Read many bhavcopies, keeping only rows for ``symbol`` and ``kind``.

    ``sources`` is a folder of bhavcopies or a list of files. Files whose name
    dates them outside ``start``..``end`` are skipped without being opened.
    Filtering happens file by file, so a year of data fits in little memory.
    """
    if isinstance(sources, (str, Path)):
        paths = sorted(Path(sources).iterdir())
    else:
        paths = [Path(p) for p in sources]
    frames = []
    for path in paths:
        if not path.is_file() or path.suffix not in (".zip", ".csv"):
            continue
        day = date_from_name(path.name)
        if day is not None and ((start and day < start) or (end and day > end)):
            continue
        frame = read(path)
        if symbol is not None:
            frame = frame[frame["symbol"] == symbol]
        if kind is not None:
            frame = frame[frame["kind"] == kind]
        if start is not None:
            frame = frame[frame["date"] >= start]
        if end is not None:
            frame = frame[frame["date"] <= end]
        frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    return pd.concat(frames, ignore_index=True).sort_values(["date", "expiry", "strike", "right"])


def _read_csv(source: str | Path | bytes) -> pd.DataFrame:
    if isinstance(source, bytes):
        data = source
    else:
        data = Path(source).read_bytes()
    if zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = [n for n in archive.namelist() if n.lower().endswith(".csv")]
            if not members:
                raise ValueError(f"{source!r} contains no CSV file")
            data = archive.read(members[0])
    return pd.read_csv(io.BytesIO(data), low_memory=False)


def _from_udiff(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw[raw["FinInstrmTp"].isin(_UDIFF_KIND)]
    kinds = raw["FinInstrmTp"].map(lambda t: _UDIFF_KIND[t][0])
    index = raw["FinInstrmTp"].map(lambda t: _UDIFF_KIND[t][1])
    expiry = raw.get("FininstrmActlXpryDt", raw["XpryDt"]).fillna(raw["XpryDt"])
    lot = pd.to_numeric(raw["NewBrdLotQty"], errors="coerce")
    volume = pd.to_numeric(raw["TtlTradgVol"], errors="coerce")
    option = kinds == "OPT"
    return _tidy(
        pd.DataFrame(
            {
                "date": raw["TradDt"],
                "symbol": raw["TckrSymb"],
                "kind": kinds,
                "index": index,
                "expiry": expiry,
                "strike": raw["StrkPric"].where(option),
                "right": raw["OptnTp"].where(option, ""),
                "open": raw["OpnPric"],
                "high": raw["HghPric"],
                "low": raw["LwPric"],
                "close": raw["ClsPric"],
                "settle": raw["SttlmPric"],
                "underlying": raw["UndrlygPric"],
                "lot_size": lot,
                "open_interest": raw["OpnIntrst"],
                "contracts": (volume / lot).where(lot > 0),
            }
        ),
        date_format="%Y-%m-%d",
    )


def _from_legacy(raw: pd.DataFrame) -> pd.DataFrame:
    instrument = raw["INSTRUMENT"].astype(str).str.strip()
    raw = raw[instrument.isin(_LEGACY_KIND)]
    instrument = instrument[raw.index]
    kinds = instrument.map(lambda t: _LEGACY_KIND[t][0])
    option = kinds == "OPT"
    return _tidy(
        pd.DataFrame(
            {
                "date": raw["TIMESTAMP"],
                "symbol": raw["SYMBOL"],
                "kind": kinds,
                "index": instrument.map(lambda t: _LEGACY_KIND[t][1]),
                "expiry": raw["EXPIRY_DT"],
                "strike": raw["STRIKE_PR"].where(option),
                "right": raw["OPTION_TYP"].where(option, ""),
                "open": raw["OPEN"],
                "high": raw["HIGH"],
                "low": raw["LOW"],
                "close": raw["CLOSE"],
                "settle": raw["SETTLE_PR"],
                "underlying": np.nan,
                "lot_size": np.nan,
                "open_interest": raw["OPEN_INT"],
                "contracts": raw["CONTRACTS"],
            }
        ),
        date_format="%d-%b-%Y",
    )


def _tidy(frame: pd.DataFrame, date_format: str) -> pd.DataFrame:
    for column in ("symbol", "right"):
        frame[column] = frame[column].fillna("").astype(str).str.strip()
    for column in ("date", "expiry"):
        text = frame[column].astype(str).str.strip().str.title()
        frame[column] = pd.to_datetime(text, format=date_format).dt.date
    numeric = ["strike", "open", "high", "low", "close", "settle", "underlying", "lot_size"]
    numeric += ["open_interest", "contracts"]
    for column in numeric:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["index"] = frame["index"].astype(bool)
    return frame[COLUMNS].reset_index(drop=True)
