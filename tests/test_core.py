import numpy as np
import pandas as pd
import pytest
from quant_ledger._native import path_stats

from quant_ledger.data import fixture, parquet, read_bars, validate


def test_parquet_roundtrip(tmp_path):
    bars = fixture(10)
    path = tmp_path / "a'b.parquet"
    parquet(bars.sample(frac=1), path)
    pd.testing.assert_frame_equal(read_bars(path), bars)


@pytest.mark.parametrize(
    "kind", ["duplicate", "hole", "naive", "bad_range", "nan", "negative_volume", "symbol"]
)
def test_data_rejected(kind):
    b = fixture(4)
    if kind == "duplicate":
        b = pd.concat([b, b.iloc[:1]])
    if kind == "hole":
        b = b.iloc[1:]
    if kind == "naive":
        b.ts = b.ts.dt.tz_localize(None)
    if kind == "bad_range":
        b.loc[0, "low"] = 10000
    if kind == "nan":
        b.loc[0, "high"] = np.nan
    if kind == "negative_volume":
        b.loc[0, "volume"] = -1
    if kind == "symbol":
        b.loc[0, "symbol"] = ""
    with pytest.raises(ValueError):
        validate(b)


def test_native_against_numpy():
    nav = np.random.default_rng(4).uniform(50, 120, 2000)[::2]
    r, dd, mu, sd = path_stats(nav, 100)
    levels = np.r_[100, nav]
    ref = np.diff(levels) / levels[:-1]
    np.testing.assert_allclose(r, ref, atol=1e-14)
    np.testing.assert_allclose(dd, nav / np.maximum.accumulate(levels)[1:] - 1)
    np.testing.assert_allclose([mu, sd], [ref.mean(), ref.std(ddof=1)])


@pytest.mark.parametrize("bad", [[], [0], [-1], [np.inf], [np.nan], [[1, 2]]])
def test_native_rejects_bad_paths(bad):
    with pytest.raises(ValueError):
        path_stats(np.array(bad), 100)
