"""Rebuild one pinned public panel from verified spot archives."""

import hashlib
import io
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

import pandas as pd

from .data import FIELDS, validate

LOCK = Path(__file__).with_name("archives.json")


def _month(item: tuple[str, str], cache: Path) -> pd.DataFrame:
    name, digest = item
    symbol = name.split("-")[0]
    path = cache / name
    if path.exists():
        raw = path.read_bytes()
    else:
        url = f"https://data.binance.vision/data/spot/monthly/klines/{symbol}/1d/{name}"
        for i in range(4):
            try:
                with urlopen(url, timeout=25) as response:
                    raw = response.read(2_000_000)
                break
            except OSError:
                if i == 3:
                    raise
                time.sleep(2**i)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"checksum mismatch: {name}")
    if not path.exists():
        path.write_bytes(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        frame = pd.read_csv(
            io.BytesIO(archive.read(name.replace(".zip", ".csv"))), header=None, usecols=range(6)
        )
    frame.columns = ["ts", *FIELDS]
    frame["ts"] = pd.to_datetime(frame.ts, unit="ms", utc=True)
    frame["symbol"] = symbol
    return frame


def historical(cache: Path) -> pd.DataFrame:
    cache.mkdir(parents=True, exist_ok=True)
    pins = json.loads(LOCK.read_text())
    with ThreadPoolExecutor(max_workers=4) as pool:
        bars = validate(
            pd.concat(pool.map(lambda item: _month(item, cache), pins.items()), ignore_index=True)
        )
    expected = pd.date_range("2022-01-01", "2024-12-31", tz="UTC")
    if not expected.equals(pd.DatetimeIndex(bars.ts.unique())) or set(bars.symbol) != {
        "BTCUSDT",
        "ETHUSDT",
    }:
        raise ValueError("historical calendar mismatch")
    return bars
