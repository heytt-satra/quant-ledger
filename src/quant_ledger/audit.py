"""Rebuild inventory and cash from exported fills outside the event loop."""

import numpy as np
import pandas as pd


def _equal(a, b):
    np.testing.assert_allclose(a, b, atol=1e-7, rtol=1e-10, equal_nan=False)


def reconcile(bars, book, attr, orders, cfg, multiplier):
    initial = cfg["capital"]
    calendar = pd.DatetimeIndex(bars.ts.unique())
    dates = pd.DatetimeIndex(book.ts)
    if not dates.equals(calendar[-len(dates) :]):
        raise ValueError("ledger calendar mismatch")
    index = pd.MultiIndex.from_product(
        [dates, sorted(bars.symbol.unique())], names=["ts", "symbol"]
    )
    positions = attr.set_index(["ts", "symbol"]).sort_index()
    if not positions.index.equals(index):
        raise ValueError("incomplete attribution")
    panel = bars.set_index(["ts", "symbol"]).sort_index()
    _equal(positions.close, panel.loc[index, "close"])
    _equal(
        positions.net_pnl,
        positions.overnight + positions.intraday - positions.fees - positions.slippage,
    )
    _equal(book["return"], book.nav.to_numpy() / np.r_[initial, book.nav.iloc[:-1]] - 1)
    _equal(book.drawdown, book.nav / np.maximum.accumulate(np.r_[initial, book.nav])[1:] - 1)
    if orders.empty:
        _equal(positions.quantity, 0)
        _equal(book.cash, initial)
        _equal(book.fees, 0)
        _equal(book.slippage, 0)
        return
    if orders.duplicated(["ts", "symbol"]).any() or not orders.order_id.is_unique:
        raise ValueError("duplicate execution")
    when = calendar.get_indexer(orders.ts)
    if (
        (when < 1).any()
        or not orders.ts.isin(dates).all()
        or not calendar[when - 1].equals(pd.DatetimeIndex(orders.decision_ts))
    ):
        raise ValueError("order is not for the next session")
    keys = pd.MultiIndex.from_arrays([orders.ts, orders.symbol])
    prior = pd.MultiIndex.from_arrays([orders.decision_ts, orders.symbol])
    volume = panel.loc[prior, "volume"].to_numpy()
    reference = panel.loc[keys, "open"].to_numpy()
    _equal(orders.reference, reference)
    fill = orders.filled.to_numpy()
    if (
        (abs(fill) > volume * cfg["participation"] + 1e-9).any()
        or (abs(fill) > abs(orders.requested) + 1e-9).any()
        or (fill * orders.requested < 0).any()
    ):
        raise ValueError("invalid fill size or direction")
    ratio = np.divide(abs(fill), volume, out=np.zeros_like(fill), where=volume > 0)
    slip = multiplier * (cfg["half_spread_bps"] + cfg["impact_bps"] * np.sqrt(ratio)) / 10000
    traded = fill != 0
    _equal(orders.price[traded], (reference * (1 + np.sign(fill) * slip))[traded])
    _equal(orders.fee, abs(fill) * orders.price * cfg["fee_bps"] * multiplier / 10000)
    _equal(orders.slippage, fill * (orders.price - reference))
    flow = (
        (-fill * orders.price - orders.fee).groupby(orders.ts).sum().reindex(dates, fill_value=0.0)
    )
    _equal(book.cash, initial + flow.cumsum())
    fills = orders.set_index(["ts", "symbol"])[["filled", "fee", "slippage"]].reindex(
        index, fill_value=0.0
    )
    _equal(positions.quantity, fills.filled.groupby(level="symbol").cumsum())
    _equal(positions.fees, fills.fee)
    _equal(positions.slippage, fills.slippage)
