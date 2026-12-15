"""One complete synchronized OHLCV panel. Timestamps label session starts."""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

FIELDS = ["open", "high", "low", "close", "volume"]
KEY = ["ts", "symbol"]


def validate(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty or not frame.columns.is_unique or set(frame) != set(KEY + FIELDS):
        raise ValueError("expected nonempty ts,symbol,open,high,low,close,volume")
    bars = frame[KEY + FIELDS].copy()
    if not isinstance(bars.ts.dtype, pd.DatetimeTZDtype) or bars.ts.isna().any():
        raise ValueError("ts must have a time zone")
    bars["ts"] = bars.ts.dt.tz_convert("UTC").astype("datetime64[ns, UTC]")
    if not bars.ts.eq(bars.ts.dt.normalize()).all():
        raise ValueError("expected UTC midnight session labels")
    if (
        not bars.symbol.map(lambda x: isinstance(x, str)).all()
        or not bars.symbol.str.fullmatch(r"[A-Za-z0-9._-]{1,40}").all()
    ):
        raise ValueError("invalid symbol")
    if bars.duplicated(KEY).any() or len(bars) != bars.ts.nunique() * bars.symbol.nunique():
        raise ValueError("duplicate or incomplete cross section")
    if not all(
        pd.api.types.is_numeric_dtype(bars[c]) and bars[c].dtype.kind in "iuf" for c in FIELDS
    ):
        raise ValueError("numeric OHLCV required")
    bars[FIELDS] = bars[FIELDS].astype(float)
    if (
        not np.isfinite(bars[FIELDS].to_numpy()).all()
        or (bars.low <= 0).any()
        or (bars.volume < 0).any()
    ):
        raise ValueError("nonfinite, nonpositive price or negative volume")
    if (bars.low > bars[["open", "close"]].min(axis=1)).any() or (
        bars.high < bars[["open", "close"]].max(axis=1)
    ).any():
        raise ValueError("inconsistent bar range")
    return bars.sort_values(KEY).reset_index(drop=True)


def read_bars(path: Path) -> pd.DataFrame:
    with duckdb.connect(config={"threads": 2}) as db:
        db.execute("SET TimeZone='UTC'")
        return validate(db.read_parquet(str(path)).df())


def parquet(frame: pd.DataFrame, path: Path) -> None:
    with duckdb.connect(config={"threads": 2}) as db:
        db.from_df(frame).write_parquet(str(path), compression="zstd")


def fixture(n: int = 540, seed: int = 17) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2020-01-01", periods=n, tz="UTC")
    rows = []
    for i, symbol in enumerate(("ALPHA", "BETA", "GAMMA")):
        close = (50 + i * 40) * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n)))
        start = np.r_[close[0], close[:-1]] * np.exp(rng.normal(0, 0.003, n))
        rows.append(
            pd.DataFrame(
                dict(
                    ts=dates,
                    symbol=symbol,
                    open=start,
                    high=np.maximum(start, close) * 1.01,
                    low=np.minimum(start, close) * 0.99,
                    close=close,
                    volume=rng.integers(10000, 50000, n),
                )
            )
        )
    return validate(pd.concat(rows, ignore_index=True))
