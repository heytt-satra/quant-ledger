"""Rolling calibration and genuinely continuous out-of-sample portfolios."""

import math
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from ._native import path_stats
from .data import validate
from .engine import Config, Result, momentum, simulate


def metrics(result: Result, cfg: Config) -> dict:
    book = result.ledger
    returns, dd, mean, sd = path_stats(book.nav.to_numpy(), cfg.capital)
    rf = math.expm1(math.log1p(cfg.annual_rf) / cfg.periods)
    excess = returns - rf
    downside = np.sqrt(np.mean(np.minimum(excess, 0) ** 2))
    tail = np.sort(returns)[: math.ceil(len(returns) / 20)]
    duration = longest = 0
    for d in dd:
        duration = duration + 1 if d < 0 else 0
        longest = max(duration, longest)
    return dict(
        sessions=len(returns),
        total_return=float(book.nav.iloc[-1] / cfg.capital - 1),
        annual_volatility=sd * math.sqrt(cfg.periods),
        sharpe=(mean - rf) * math.sqrt(cfg.periods) / sd if sd > 1e-15 else None,
        sortino=float(excess.mean() * math.sqrt(cfg.periods) / downside)
        if downside > 1e-15
        else None,
        max_drawdown=float(dd.min()),
        underwater_sessions=longest,
        var95=float(-tail[-1]),
        expected_shortfall95=float(-tail.mean()),
        turnover=float(book.turnover.sum()),
        mean_gross=float(book.gross.mean()),
        fees=float(book.fees.sum()),
        slippage=float(book.slippage.sum()),
        net_pnl=float(book.nav.iloc[-1] - cfg.capital),
        orders=len(result.orders),
        partial=int(result.orders.status.eq("partial").sum()),
        rejected=int(result.orders.status.eq("rejected").sum()),
        locked=bool(book.locked.iloc[-1]),
    )


@dataclass(frozen=True)
class Plan:
    train: int = 252
    test: int = 63
    gap: int = 1
    candidates: tuple[int, ...] = (10, 30, 60, 90)

    def __post_init__(self):
        if not self.candidates or not all(
            type(x) is int for x in (self.train, self.test, self.gap, *self.candidates)
        ):
            raise ValueError("integer window lengths required")
        if (
            self.gap < 1
            or self.test < 1
            or self.train <= max(self.candidates) + 2
            or min(self.candidates) < 1
            or max(self.candidates) > 255
            or len(set(self.candidates)) != len(self.candidates)
        ):
            raise ValueError("invalid windows, gap or lookbacks")

    def folds(self, n: int):
        if n <= self.train + self.gap:
            raise ValueError("insufficient history for one test session")
        for start in range(self.train + self.gap, n, self.test):
            yield start - self.gap - self.train, start - self.gap, start, min(n, start + self.test)


@dataclass
class Study:
    folds: pd.DataFrame
    runs: dict[str, Result]
    summary: dict


DEFAULT_CONFIG = Config()
DEFAULT_PLAN = Plan()


def walk_forward(
    bars: pd.DataFrame, cfg: Config = DEFAULT_CONFIG, plan: Plan = DEFAULT_PLAN
) -> Study:
    bars = validate(bars)
    dates = pd.DatetimeIndex(bars.ts.unique())
    size = bars.symbol.nunique()
    budget = min(0.9, cfg.max_gross, cfg.max_weight * size)
    signals = {k: momentum(k, budget) for k in sorted(plan.candidates)}
    schedule = {}
    audit = []
    first = plan.train + plan.gap
    for fold, (left, right, start, stop) in enumerate(plan.folds(len(dates)), 1):
        # Physically isolate training rows. All candidates receive identical warm-up.
        train = bars.iloc[left * size : right * size]
        scores = {}
        for k, rule in signals.items():
            book = simulate(train, rule, cfg, start=max(signals) + 1)
            scores[k] = metrics(book, cfg)["sharpe"]

        def score(k, scores=scores):
            return (-math.inf if scores[k] is None else scores[k], -k)

        winner = max(signals, key=score)
        for k in signals:
            audit.append(
                (
                    fold,
                    dates[left],
                    dates[right - 1],
                    dates[start - 1],
                    dates[start],
                    dates[stop - 1],
                    stop - start,
                    k,
                    scores[k],
                    k == winner,
                )
            )
        for t in dates[start - 1 : stop - 1]:
            schedule[t] = signals[winner]

    def selected(s):
        return schedule[s.session](s)

    def passive(s):
        if s.session == dates[first - 1]:
            return dict.fromkeys(s.symbols, budget / size)
        return None

    stress = replace(
        cfg,
        fee_bps=2 * cfg.fee_bps,
        half_spread_bps=2 * cfg.half_spread_bps,
        impact_bps=2 * cfg.impact_bps,
    )
    runs = {}
    summary = {}
    for name, strategy, assumptions in [
        ("selected", selected, cfg),
        ("double_cost", selected, stress),
        ("buy_hold", passive, cfg),
    ]:
        result = simulate(bars, strategy, assumptions, start=first)
        runs[name] = result
        summary[name] = metrics(result, assumptions)
        ret, dd, _, _ = path_stats(result.ledger.nav.to_numpy(), cfg.capital)
        result.ledger["return"] = ret
        result.ledger["drawdown"] = dd
    return Study(
        pd.DataFrame(
            audit,
            columns=[
                "fold",
                "train_start",
                "train_end",
                "decision",
                "test_start",
                "test_end",
                "sessions",
                "lookback",
                "train_sharpe",
                "selected",
            ],
        ),
        runs,
        summary,
    )
