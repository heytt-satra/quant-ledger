"""Close signals, overnight orders, open executions, close accounting."""

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from math import isfinite, sqrt

import numpy as np
import pandas as pd

from .data import validate


@dataclass(frozen=True)
class Config:
    capital: float = 100_000
    fee_bps: float = 5
    half_spread_bps: float = 2
    impact_bps: float = 10
    participation: float = 0.02
    max_weight: float = 0.5
    max_gross: float = 0.95
    drawdown_stop: float = 0.3
    periods: int = 365
    annual_rf: float = 0

    def __post_init__(self):
        if not all(isfinite(v) for v in asdict(self).values()):
            raise ValueError("finite configuration required")
        if (
            self.capital <= 0
            or not isinstance(self.periods, int)
            or self.periods < 1
            or self.annual_rf <= -1
        ):
            raise ValueError("invalid capital, periods or risk-free rate")
        if not all(
            0 < x <= 1
            for x in (self.participation, self.max_weight, self.max_gross, self.drawdown_stop)
        ):
            raise ValueError("limits must be in (0,1]")
        costs = (self.fee_bps, self.half_spread_bps, self.impact_bps)
        if min(costs) < 0 or sum(costs) >= 10000:
            raise ValueError("invalid cost assumptions")


@dataclass(frozen=True)
class Snapshot:
    session: pd.Timestamp
    symbols: tuple[str, ...]
    closes: tuple[tuple[float, ...], ...]  # per symbol, oldest first
    positions: tuple[float, ...]
    equity: float


Strategy = Callable[[Snapshot], Mapping[str, float] | None]


@dataclass
class Result:
    ledger: pd.DataFrame
    attribution: pd.DataFrame
    orders: pd.DataFrame


def momentum(lookback: int, budget: float = 0.9) -> Strategy:
    if not isinstance(lookback, int) or lookback < 1 or lookback > 255:
        raise ValueError("lookback must be 1..255")

    def decide(state: Snapshot):
        return {
            symbol: budget / len(state.symbols)
            for symbol, history in zip(state.symbols, state.closes, strict=True)
            if len(history) > lookback and history[-1] > history[-1 - lookback]
        }

    return decide


def _fill(request, price, volume, capacity, cfg):
    """Cap using lagged liquidity and solve the nonlinear buy budget by bisection."""
    if volume <= 0:
        return 0.0, price, "no_liquidity"
    size = min(abs(request), cfg.participation * volume)
    side = 1 if request > 0 else -1

    def quote(q):
        slip = (cfg.half_spread_bps + cfg.impact_bps * sqrt(q / volume)) / 10000
        return price * (1 + side * slip)

    reason = "volume" if size < abs(request) else "complete"
    if side > 0:

        def debit(q):
            return q * quote(q) * (1 + cfg.fee_bps / 10000)

        if debit(size) > capacity:
            lo, hi = 0.0, size
            for _ in range(55):
                mid = (lo + hi) / 2
                if debit(mid) <= capacity:
                    lo = mid
                else:
                    hi = mid
            size, reason = lo, "buying_power"
    return side * size, quote(size), reason


ORDER_COLUMNS = [
    "order_id",
    "decision_ts",
    "ts",
    "symbol",
    "requested",
    "filled",
    "expired",
    "reference",
    "price",
    "fee",
    "slippage",
    "status",
    "reason",
    "forced",
]


def simulate(
    bars: pd.DataFrame,
    strategy: Strategy,
    cfg: Config = Config(),
    *,
    start: int = 0,
    stop: int | None = None,
) -> Result:
    """Score [start, stop). A nonzero start allows a decision at the preceding close."""
    data = validate(bars)
    wide = data.pivot(index="ts", columns="symbol", values=["open", "close", "volume"])
    dates = wide.index
    names = tuple(wide["close"].columns)
    opens, closes, volumes = (wide[k].to_numpy() for k in ("open", "close", "volume"))
    stop = len(dates) if stop is None else stop
    if not 0 <= start < stop <= len(dates):
        raise ValueError("empty or invalid interval")
    cash = nav = peak = float(cfg.capital)
    qty = np.zeros(len(names))
    basis = qty.copy()
    pending = qty.copy()
    locked = False
    ledger, attribution, orders = [], [], []
    cumulative_realized = 0.0
    for i in range(max(0, start - 1), stop):
        close = closes[i]
        if i >= start:
            prior = closes[i - 1] if i else close
            opening = opens[i]
            overnight = qty * (opening - prior)
            fees = np.zeros_like(qty)
            slips = np.zeros_like(qty)
            turnover = 0.0
            realized = np.zeros_like(qty)
            # Release cash before buys. Within a side use stable symbol priority.
            for j in sorted(np.flatnonzero(pending), key=lambda j: pending[j] > 0):
                request = pending[j]
                market_value = qty @ opening
                equity = cash + market_value
                capacity = max(
                    0.0,
                    min(
                        cash,
                        cfg.max_gross * equity - market_value,
                        cfg.max_weight * equity - qty[j] * opening[j],
                    ),
                )
                fill, price, reason = _fill(request, opening[j], volumes[i - 1, j], capacity, cfg)
                fees[j] = abs(fill) * price * cfg.fee_bps / 10000
                slips[j] = fill * (price - opening[j])
                turnover += abs(fill) * price
                cash -= fill * price + fees[j]
                if fill > 0:
                    basis[j] = (qty[j] * basis[j] + fill * price + fees[j]) / (qty[j] + fill)
                elif fill < 0:
                    realized[j] = -fill * (price - basis[j]) - fees[j]
                qty[j] += fill
                if qty[j] == 0:
                    basis[j] = 0.0
                status = "filled" if reason == "complete" else ("partial" if fill else "rejected")
                orders.append(
                    [
                        len(orders) + 1,
                        dates[i - 1],
                        dates[i],
                        names[j],
                        request,
                        fill,
                        request - fill,
                        opening[j],
                        price,
                        fees[j],
                        slips[j],
                        status,
                        reason,
                        locked,
                    ]
                )
            intraday = qty * (close - opening)
            pnl = overnight + intraday - fees - slips
            unrealized = qty * (close - basis)
            cumulative_realized += realized.sum()
            previous = nav
            nav = cash + qty @ close
            peak = max(peak, nav)
            tol = 1e-9 * max(cfg.capital, nav)
            if (
                not isfinite(nav)
                or nav <= 0
                or cash < -tol
                or (qty < 0).any()
                or abs(nav - previous - pnl.sum()) > tol
                or abs(nav - cfg.capital - cumulative_realized - unrealized.sum()) > tol
            ):
                raise ArithmeticError(f"accounting invariant failed at {dates[i]}")
            locked = locked or nav <= peak * (1 - cfg.drawdown_stop)
            ledger.append(
                (
                    dates[i],
                    cash,
                    nav,
                    qty @ close / nav,
                    turnover / previous,
                    fees.sum(),
                    slips.sum(),
                    nav - previous,
                    cumulative_realized,
                    unrealized.sum(),
                    locked,
                )
            )
            for j, symbol in enumerate(names):
                attribution.append(
                    (
                        dates[i],
                        symbol,
                        qty[j],
                        close[j],
                        basis[j],
                        overnight[j],
                        intraday[j],
                        fees[j],
                        slips[j],
                        pnl[j],
                        realized[j],
                        unrealized[j],
                    )
                )
        if i == stop - 1:
            break
        pending = np.zeros_like(qty)
        if locked:
            pending = -qty.copy()
            continue
        snapshot = Snapshot(
            dates[i],
            names,
            tuple(tuple(col) for col in closes[max(0, i - 255) : i + 1].T),
            tuple(qty),
            nav,
        )
        target = strategy(snapshot)
        if target is None:
            continue
        if set(target) - set(names):
            raise ValueError("unknown instrument")
        weights = np.array([target.get(symbol, 0.0) for symbol in names], dtype=float)
        if (
            weights.shape != qty.shape
            or not np.isfinite(weights).all()
            or (weights < 0).any()
            or (weights > cfg.max_weight).any()
            or weights.sum() > cfg.max_gross + 1e-12
        ):
            raise ValueError("target breaches long-only exposure limits")
        pending = weights * nav / close - qty
        pending[np.abs(pending) * close < 1e-10] = 0.0
    return Result(
        pd.DataFrame(
            ledger,
            columns=[
                "ts",
                "cash",
                "nav",
                "gross",
                "turnover",
                "fees",
                "slippage",
                "net_pnl",
                "realized_to_date",
                "unrealized",
                "locked",
            ],
        ),
        pd.DataFrame(
            attribution,
            columns=[
                "ts",
                "symbol",
                "quantity",
                "close",
                "avg_cost",
                "overnight",
                "intraday",
                "fees",
                "slippage",
                "net_pnl",
                "realized",
                "unrealized",
            ],
        ),
        pd.DataFrame(orders, columns=ORDER_COLUMNS),
    )
