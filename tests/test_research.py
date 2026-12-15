import numpy as np
import pandas as pd
import pytest

from quant_ledger.data import fixture
from quant_ledger.engine import Config, simulate
from quant_ledger.research import Plan, metrics, walk_forward

PLAN = Plan(36, 12, 2, (3, 8))


def test_folds_exclusive_and_partial():
    assert list(PLAN.folds(65)) == [(0, 36, 38, 50), (12, 48, 50, 62), (24, 60, 62, 65)]
    with pytest.raises(ValueError):
        list(PLAN.folds(38))
    with pytest.raises(ValueError):
        Plan(gap=0)


def test_future_prices_cannot_select_first_rule():
    b = fixture(65)
    a = walk_forward(b, plan=PLAN)
    b.loc[b.ts >= b.ts.unique()[38], ["open", "close", "low", "high"]] *= 0.5
    c = walk_forward(b, plan=PLAN)
    pd.testing.assert_frame_equal(a.folds.iloc[:2], c.folds.iloc[:2])
    assert (a.folds.train_end < a.folds.decision).all()
    assert (a.folds.decision < a.folds.test_start).all()
    assert a.folds.groupby("fold").selected.sum().eq(1).all()
    for run in a.runs.values():
        assert len(run.ledger) == 27
        assert run.ledger.ts.is_unique
        assert run.ledger.net_pnl.sum() == pytest.approx(run.ledger.nav.iloc[-1] - 100000)
        assert (1 + run.ledger["return"]).prod() == pytest.approx(run.ledger.nav.iloc[-1] / 100000)


def test_flat_strategy_has_no_sharpe():
    r = simulate(fixture(10), lambda s: None)
    m = metrics(r, Config())
    assert m["sharpe"] is None and m["max_drawdown"] == 0 and m["sortino"] is None


def test_tail_and_first_day_drawdown():
    r = simulate(fixture(20), lambda s: None)
    r.ledger["nav"] = np.array([90, 80, 100, 110] + [110] * 16, dtype=float)
    m = metrics(r, Config(capital=100))
    assert m["expected_shortfall95"] == pytest.approx(1 - 80 / 90)
    assert m["underwater_sessions"] == 2
    assert m["max_drawdown"] == pytest.approx(-0.2)


def test_tie_break_is_order_independent():
    b = fixture(46)
    b[["open", "high", "low", "close"]] = 100.0
    result = walk_forward(b, plan=Plan(36, 12, 2, (8, 3)))
    assert result.folds.query("selected").lookback.tolist() == [3]
    assert result.runs["selected"].orders.empty
