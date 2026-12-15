"""Portable HTML without JavaScript, external fonts or network requests."""

from html import escape

import numpy as np

from .research import Study

NAMES = {"selected": "Walk-forward", "buy_hold": "Passive + stop", "double_cost": "Double costs"}
COLORS = {"selected": "#087b69", "buy_hold": "#5466bd", "double_cost": "#c36a28"}


def chart(study, field, capital):
    series = {k: study.runs[k].ledger[field].to_numpy() for k in NAMES}
    if field == "nav":
        series = {k: v / capital - 1 for k, v in series.items()}
    lower = min(0, min(v.min() for v in series.values()))
    upper = max(0, max(v.max() for v in series.values()))
    if upper == lower:
        upper = 0.01

    def y(value):
        return 16 + 190 * (upper - value) / (upper - lower)

    svg = ['<svg viewBox="0 0 960 244" role="img" aria-label="' + field + '">']
    for tick in np.linspace(lower, upper, 5):
        svg.append(
            f'<path d="M78 {y(tick)} H946" stroke="#dae3e5"/><text x="65" y="{y(tick) + 4}" text-anchor="end">{tick:.1%}</text>'
        )
    dates = study.runs["selected"].ledger.ts
    for i in sorted(set(np.linspace(0, len(dates) - 1, 5, dtype=int))):
        x = 78 + 868 * i / max(1, len(dates) - 1)
        anchor = "start" if i == 0 else ("end" if i == len(dates) - 1 else "middle")
        svg.append(f'<text x="{x}" y="233" text-anchor="{anchor}">{dates.iloc[i]:%d %b %y}</text>')
    for key in reversed(NAMES):
        curve = series[key]
        points = " ".join(
            f"{x:.2f},{y(v):.2f}"
            for x, v in zip(np.linspace(78, 946, len(curve)), curve, strict=True)
        )
        dash = 'stroke-dasharray="5 4"' if key == "double_cost" else ""
        svg.append(
            f'<polyline points="{points}" fill="none" stroke="{COLORS[key]}" stroke-width="2" {dash}/>'
        )
    return "".join(svg) + "</svg>"


def render(study: Study, capital: float, source: str) -> str:
    selected = study.runs["selected"]
    dates = selected.ledger.ts
    summary = study.summary["selected"]

    def ratio(v):
        return "—" if v is None else f"{v:.2f}"

    rows = ""
    for k, name in NAMES.items():
        m = study.summary[k]
        rows += f"""<tr><th><b style="color:{COLORS[k]}">●</b> {escape(name)}</th>
        <td>{m["total_return"]:.2%}</td><td>{ratio(m["sharpe"])}</td><td>{m["annual_volatility"]:.2%}</td>
        <td>{m["max_drawdown"]:.2%}</td><td>{m["expected_shortfall95"]:.2%}</td>
        <td>{m["fees"] + m["slippage"]:,.2f}</td><td>{m["orders"]}</td></tr>"""
    attrs = selected.attribution.groupby("symbol")[
        ["overnight", "intraday", "fees", "slippage", "net_pnl"]
    ].sum()
    attrs.columns = ["Overnight", "Intraday", "Fees", "Slippage", "Net PnL"]
    attrs.index.name = None
    folds = study.folds[study.folds.selected].copy()
    for c in ("train_start", "train_end", "decision", "test_start", "test_end"):
        folds[c] = folds[c].dt.strftime("%Y-%m-%d")
    folds = folds.drop(columns="selected")
    folds.columns = [
        "Fold",
        "Train from",
        "Train to",
        "Signal",
        "Test from",
        "Test to",
        "Days",
        "Lookback",
        "Fit Sharpe",
    ]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Quant Ledger · Walk-forward study</title><style>
    *{{box-sizing:border-box}}body{{background:#f4f6f5;color:#182d38;font:15px/1.5 system-ui;margin:0}}
    main{{max-width:1080px;margin:auto;padding:36px 4%}}header{{border-top:5px solid #087b69;padding-top:22px}}
    h1{{font:normal clamp(32px,5vw,54px) Georgia;margin:8px 0}}h2{{font-size:19px;margin:0 0 16px}}
    small{{color:#087b69;font-weight:700;letter-spacing:2px}}p,text{{color:#4c626d;fill:#4c626d}}
    section{{margin:16px 0;padding:22px;background:white;border:1px solid #dae3e5;border-radius:9px;overflow:auto;break-inside:avoid}}
    table{{width:100%;white-space:nowrap;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums;border:0}}
    td,th{{border:0;border-bottom:1px solid #e2e9ea;padding:9px;text-align:right}}th:first-child{{text-align:left}}
    svg{{width:100%;min-width:540px;font-size:13px}}.legend{{display:flex;gap:20px;flex-wrap:wrap;font-weight:600}}
    </style><main><header><small>QUANT LEDGER &nbsp; / &nbsp; RESEARCH REPORT</small><h1>Walk-forward performance</h1>
    <p>{escape(source)} · {dates.iloc[0]:%d %b %Y} – {dates.iloc[-1]:%d %b %Y} UTC · {len(dates)} out-of-sample sessions</p></header>
    <section><h2>Net results</h2><table><tr><th>Portfolio</th><th>Return</th><th>Sharpe</th><th>Volatility</th><th>Max DD</th><th>ES 95%</th><th>Costs</th><th>Orders</th></tr>{rows}</table>
    <p>Initial capital {capital:,.2f} · Ending equity {selected.ledger.nav.iloc[-1]:,.2f} · Drawdown lock {"triggered" if summary["locked"] else "clear"}</p></section>
    <section><h2>Cumulative return</h2><div class="legend">{"".join(f'<span style="color:{COLORS[k]}">● {name}</span>' for k, name in NAMES.items())}</div>
    {chart(study, "nav", capital)}<h2>Drawdown from peak</h2>{chart(study, "drawdown", capital)}</section>
    <section><h2>Walk-forward PnL by instrument</h2>{attrs.to_html(border=0, float_format=lambda v: f"{v:,.2f}")}</section>
    <section><h2>Selected lookbacks</h2>{folds.to_html(index=False, border=0, na_rep="—", float_format=lambda v: f"{v:.2f}")}</section>
    <p>Simulated, long-only, next-open fills. The passive portfolio uses the same drawdown lock. Open inventory is marked at the final close. Costs include commissions, half-spread and impact. ES is the mean loss in the worst 5% of sessions. Historical results do not forecast future returns.</p></main></html>"""
