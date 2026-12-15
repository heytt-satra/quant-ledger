from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from quant_ledger.data import fixture
from quant_ledger.engine import Config, momentum, simulate

FREE = Config(
    capital=1000,
    fee_bps=0,
    half_spread_bps=0,
    impact_bps=0,
    max_weight=1,
    max_gross=1,
    participation=1,
)


def tape(opens=(10, 12, 16), closes=(10, 15, 18), volume=1000):
    return pd.DataFrame(
        dict(
            ts=pd.date_range("2024-01-01", periods=len(opens), tz="UTC"),
            symbol="A",
            open=opens,
            high=np.maximum(opens, closes),
            low=np.minimum(opens, closes),
            close=closes,
            volume=volume,
        )
    )


def round_trip(s):
    return {} if s.positions[0] else {"A": 0.5}


def test_next_open_quantity_and_round_trip():
    result = simulate(tape(), round_trip, FREE)
    assert result.orders.filled.tolist() == [50, -50]
    assert result.ledger.nav.tolist() == [1000, 1150, 1200]
    assert result.attribution.overnight.tolist() == [0, 0, 50]
    assert result.attribution.intraday.tolist() == [0, 150, 0]
    assert result.ledger.realized_to_date.iloc[-1] == 200
    assert (result.orders.ts > result.orders.decision_ts).all()


def test_costs_and_basis():
    result = simulate(tape(), round_trip, replace(FREE, fee_bps=10, half_spread_bps=20))
    net = 50 * (16 * 0.998 * 0.999 - 12 * 1.002 * 1.001)
    assert result.ledger.nav.iloc[-1] == pytest.approx(1000 + net)
    assert result.ledger.realized_to_date.iloc[-1] == pytest.approx(net)
    assert result.ledger.slippage.sum() == pytest.approx(2.8)


def test_only_lagged_volume_limits_open_fill():
    result = simulate(tape(volume=[20, 0, 400]), round_trip, FREE)
    assert result.orders.filled.tolist() == [20, 0]
    assert result.orders.status.tolist() == ["partial", "rejected"]
    assert result.orders.expired.tolist() == [30, -20]


def test_gap_up_clips_to_cash_with_impact():
    result = simulate(tape(), lambda s: {"A": 1}, replace(FREE, fee_bps=50, impact_bps=100))
    assert result.orders.reason.iloc[0] == "buying_power"
    assert result.orders.filled.iloc[0] < 1000 / 12
    assert result.ledger.cash.min() >= -1e-9


def test_stop_retries_after_partial_and_stays_flat():
    bars = tape([10, 10, 5, 5, 5], [10, 5, 5, 5, 5], [200, 20, 100, 100, 100])
    result = simulate(bars, lambda s: {"A": 1}, FREE)
    assert result.ledger.locked.tolist() == [False, True, True, True, True]
    assert result.orders.filled.tolist() == [100, -20, -80]
    assert result.orders.forced.tolist() == [False, True, True]


@pytest.mark.parametrize("target", [{"A": -1}, {"A": 1.01}, {"B": 1}, {"A": np.nan}, {"A": np.inf}])
def test_targets(target):
    with pytest.raises(ValueError):
        simulate(tape(), lambda s: target, FREE)


def test_future_perturbation_and_daily_reconciliation():
    bars = fixture(120)
    base = simulate(bars, momentum(10))
    change = bars.ts >= bars.ts.unique()[80]
    bars.loc[change, ["open", "high", "low", "close"]] *= 3
    other = simulate(bars, momentum(10))
    pd.testing.assert_frame_equal(base.ledger.iloc[:80], other.ledger.iloc[:80])
    np.testing.assert_allclose(
        base.attribution.groupby("ts").net_pnl.sum(), base.ledger.net_pnl, atol=1e-8
    )
    np.testing.assert_allclose(
        base.ledger.realized_to_date + base.ledger.unrealized, base.ledger.nav - 100000, atol=1e-8
    )
