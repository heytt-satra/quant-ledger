# Quant Ledger

[![Validation](https://github.com/heytt-satra/quant-ledger/actions/workflows/ci.yml/badge.svg)](https://github.com/heytt-satra/quant-ledger/actions/workflows/ci.yml)
[Releases](https://github.com/heytt-satra/quant-ledger/releases) · [Run a cloud replay](https://github.com/heytt-satra/quant-ledger/actions/workflows/batch.yml) · [Example settings](examples/settings.json)

Quant Ledger is a daily, multi-asset, event-driven backtester for long-only spot portfolios. It records the decision behind each order, simulates costs and liquidity, and reconciles positions and cash every session. The included strategy is a reproducible experiment. You can replace the signal without changing the execution engine.

**[Download v1.0.2](https://github.com/heytt-satra/quant-ledger/releases/tag/v1.0.2)** · [Release checks and historical replay](https://github.com/heytt-satra/quant-ledger/actions/runs/49459390561) · [Standalone cloud run](https://github.com/heytt-satra/quant-ledger/actions/runs/49459821581)

The release passed 35 tests on each CI target. A fresh GitHub-hosted Linux runner pulled the image by digest and replayed the pinned dataset. A separate Windows installation reproduced all 11 Parquet tables and the summary metrics within tolerance. See the [build journal](#build-journal) for the full sequence, including failed release gates and their fixes.

![Historical BTC and ETH walk-forward results, passive comparison and doubled-cost sensitivity](docs/performance.png)

## Start here

For a finished study, extract `historical.zip` from a release and open **study/report.html**. The charts and tables work offline. The ZIP includes the normalized bars and the full audit trail.

For development, install Git, [uv](https://docs.astral.sh/uv/) and a C++20 compiler with Python development headers. Use recent GCC on Linux or Visual Studio Build Tools with the C++ workload and Windows SDK. The project supports CPython 3.11–3.13. CI tests both endpoints on Ubuntu and 3.13 on Windows.

```sh
git clone https://github.com/heytt-satra/quant-ledger.git
cd quant-ledger
uv sync --locked --python 3.13
uv run --no-sync pytest -q
uv run --no-sync quant-ledger run --demo --out runs/demo
uv run --no-sync quant-ledger verify runs/demo
```

The demo generates 540 synthetic sessions for three instruments with seed 17. After installation it needs no network. Use a new output path each time. The CLI rejects an existing destination.

```sh
uv run --no-sync quant-ledger run --historical --settings examples/settings.json --out runs/spot
uv run --no-sync quant-ledger verify runs/spot
uv run --no-sync quant-ledger run --input runs/spot/bars.parquet --out runs/replay
```

The historical command downloads 72 [Binance public monthly spot archives](https://data.binance.vision/) into `data/cache`. SHA-256 values from the vendor's checksum files are pinned in [archives.json](src/quant_ledger/archives.json). An incomplete download or changed cache fails closed. Move the affected cache file aside before retrying. Loading the exported bars directly skips vendor access.

## What the example found

The input has 1,096 UTC sessions per symbol from 1 January 2022 through 31 December 2024. The first 252 sessions train the rule and one separates training from execution. Fourteen rolling folds cover **843 out-of-sample sessions**, 11 September 2022 through 31 December 2024. Each account starts with 100,000 USDT. Costs and PnL use USDT. Returns are cumulative and net of modelled costs.

| Portfolio | Return | Annual volatility | Sharpe | Max drawdown | Fees + slippage |
|---|---:|---:|---:|---:|---:|
| Walk-forward | 36.26% | 33.30% | 0.568 | −30.81% | 5,700.36 |
| Same selections, twice the costs | 30.10% | 33.31% | 0.508 | −32.02% | 11,111.91 |
| Equal initial weights with the same stop | 83.48% | 42.55% | 0.831 | −30.34% | 185.62 |

The selected rule trailed the passive portfolio by **47.22 percentage points**. BTC contributed 28,348.26 and ETH 7,914.23 before rounding the combined net PnL of 36,262.49. All three accounts breached the 30% drawdown threshold on 5 August 2024. They submitted exits for the next open and stayed in cash thereafter. The flat part of each chart is a consequence of that rule. The threshold cannot guarantee an exit price.

## Technology

| Component | Responsibility |
|---|---|
| Python, dataclasses | Event sequencing, strategy API, configuration, CLI, audit and reporting |
| C++20, pybind11, setuptools | Native `std::span` kernel over NumPy buffers, GIL released during the scan, Welford sample variance |
| NumPy, pandas | Array operations, time alignment, exposure calculations and tabular ledgers |
| DuckDB, Zstandard Parquet | Typed local storage, SQL inspection and reconstruction of run artifacts |
| HTML, inline SVG | Portable report with return and drawdown charts, attribution and fold selections |
| uv, pytest, Ruff | Locked Python environment, regression tests, formatting and lint |
| GitHub Actions, Docker, GHCR | Cross-platform CI, constrained cloud batches and versioned Linux images |
| GitHub Releases, CycloneDX, SHA-256 | Downloadable distribution, Python dependency inventory and integrity checks |

## From a close to a reconciled account

1. **Validate the tape.** Supply one Parquet file with exactly `ts, symbol, open, high, low, close, volume`. Sessions are timezone-aware UTC midnights. Each symbol appears exactly once per observed session. Prices are finite and positive, high and low must enclose open and close, and base-unit volume is nonnegative. The importer sorts records and never forward-fills missing quotes. Custom calendars can omit whole sessions, so validate them against your trading calendar upstream. The pinned import checks every calendar day.
2. **Decide at the close.** A callback receives immutable tuples for up to 256 closes per symbol, current holdings and NAV. Return target weights, an empty mapping to sell everything, or `None` to place no orders. Omitted instruments get weight zero. Targets are long-only. Default limits are 50% per instrument and 95% gross. Size each order as target weight × close NAV / closing price − existing units.
3. **Execute at the next observed open.** Sell first, then buy in symbol order. Cap size at 2% of the *previous* bar's volume. Unfilled quantities expire. A new decision may submit a new order. A buy must fit cash, gross and single-name room at the open. Bisection includes the nonlinear impact and commission in the budget. Existing holdings can drift above limits after market moves.
4. **Charge costs.** Adverse price movement in basis points equals `half_spread_bps + impact_bps × sqrt(abs(fill) / previous_volume)`. The default is 2 bp plus a 10 bp coefficient. Apply 5 bp commission to absolute executed notional. A zero-volume reference rejects the order. These are illustrative parameters, with no order book or intrabar queue simulation.
5. **Mark and reconcile.** Use fractional units, float64 cash, weighted-average acquisition cost including entry fees and sale proceeds net of exit fees. Per-symbol daily PnL equals prior units × (open − prior close) + new units × (close − open) − slippage − fees. Sum it to the change in NAV. Separately check initial capital + cumulative realized + open unrealized PnL against cash + marked inventory. Fail on ledger drift beyond a scale-relative tolerance.
6. **Control drawdown.** Measure from the running peak including starting capital. On a 30% close-to-peak loss, block further entries and request liquidation on every following open until flat. This lock persists through refits. Mark any inventory remaining at the last close without inventing another execution.

### Chronological selection

[Plan.folds](src/quant_ledger/research.py) uses half-open intervals. For test start `s`, fit only on `[s − gap − train, s − gap)`. The default train, gap and test lengths are 252, 1 and 63 observed sessions. Step by the full test length and keep a partial final fold. The last gap close supplies the first tradable signal. Earlier observations can enter subsequent fits only when available at their decision time.

Each candidate starts its training simulation in cash after the same warm-up of longest lookback + 1 sessions. A positive trailing close-to-close move activates that instrument's equal share of a 90% risk budget, capped by configured limits. Inactive sleeves stay in cash. Choose the highest net training Sharpe. Undefined scores rank last, and ties choose the shortest window. The candidate list is 10, 30, 60 and 90 sessions. No model sees the test slice during selection.

Carry inventory, cash, cost basis, peak and stop state through the full test path. The passive comparison submits equal initial weights once, then holds subject to the stop. The cost stress keeps the original selections and doubles commission, half-spread and impact. Each portfolio evolves independently. The gap separates observations for this rule. Forecasts with forward labels would also require purging labels whose realization overlaps a test decision.

### Reading risk

- Use simple close-to-close NAV returns, including the move from starting cash. Annual volatility uses sample deviation times the square root of periods per year. Sharpe subtracts the geometric per-session equivalent of the annual risk-free rate before annualizing. Sortino uses root mean squared negative excess returns over all sessions. Undefined ratios are JSON null.
- Defaults use 365 periods and zero risk-free rate. Set `periods` explicitly for other calendars. Cash earns zero. Annualization is a convention and does not correct serial correlation.
- Historical 95% VaR is the loss at the boundary of the worst `ceil(n/20)` sessions. Expected shortfall is their average loss. Both are one-session loss fractions. Drawdown is signed, and duration counts consecutive observations below peak. Turnover sums absolute traded notional divided by previous NAV.
- Interpret these results as a single historical experiment. The fixed pair of surviving assets introduces selection bias. Continuous crypto markets leave virtually no time between a close and the next open. Treat this timing as an idealized fill assumption. The model omits exchange outages, funding, borrowing, taxes, lot sizes, dividends, corporate actions and currency translation. It cannot establish future profitability.

## Extend the strategy

```python
from quant_ledger.data import fixture
from quant_ledger.engine import Config, simulate
from quant_ledger.research import metrics


def weekly(snapshot):
    if snapshot.session.weekday() != 4:
        return None
    return {name: 0.8 / len(snapshot.symbols) for name in snapshot.symbols}


config = Config(capital=50_000, fee_bps=3)
result = simulate(fixture(), weekly, config)
print(metrics(result, config))
```

The callback is trusted Python. Keep external future information out of it. The API limits the supplied history and does not sandbox arbitrary user code. The built-in CLI evaluates momentum. Use the Python API to experiment with other rules.

## Audit a run

| File | What to examine |
|---|---|
| `manifest.json` | Source, package versions, Python, platform, settings, archive lock, optional Git revision and SHA-256 digests |
| `bars.parquet`, `folds.parquet` | Normalized inputs and every candidate's training score, selection and dates |
| `*_orders.parquet` | Decision and execution sessions, requested, filled and expired quantities, reference, execution price, costs, status, reason and forced flag |
| `*_ledger.parquet` | One account row per session with NAV, cash, costs, exposure, turnover, returns, drawdown and stop state |
| `*_attribution.parquet` | Quantity, basis, mark, PnL components and realized and unrealized results per instrument |
| `summary.json`, `report.html` | Machine-readable metrics and standalone visual report |

`verify` checks inventory and hashes, then replays cash and positions from the fills and reprices costs against prior volume and opening prices. It checks chronology, NAV, attribution and cumulative realized PnL. Hashes detect accidental changes. For authenticity retain a trusted release checksum separately. Output bytes may differ across platforms, so compare numeric results with tolerances. Set `QUANT_REVISION` to the source commit for a local run if desired.

```sql
SELECT symbol, round(sum(net_pnl), 2) AS pnl,
       round(sum(fees + slippage), 2) AS cost
FROM read_parquet('runs/spot/selected_attribution.parquet')
GROUP BY symbol ORDER BY symbol;
```

## Operate and release

- **CI.** Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest -q` before pushing. The [validation workflow](.github/workflows/ci.yml) repeats these on every main push and pull request. Tests cover invalid panels, native parity, first-day losses, day-order expiry, impact, overnight gaps, drawdown exits, look-ahead shocks, fold boundaries, corrupted caches and independently reconstructed balances.
- **Cloud replay.** In Actions select **Cloud replay → Run workflow** on main. Copy the `sha256:…` portion of a release's `image.txt` and select demo or historical. If the reference starts with **archive:** instead, enter the entire archive reference plus the matching release tag. The job checks the compressed image SHA-256 before loading it. The job pulls that exact container, caps it at two CPUs and 2 GiB, writes only to a mounted output directory and temporary storage, and runs verification without network. Download the verified-study artifact within 30 days. A release also retains the ZIP as an asset. No long-lived server, trading account, scheduled workload or cloud provider key is needed. Hosted minutes and storage count against GitHub allowances.
- **Cut a version.** Update the version in `pyproject.toml`, run `uv lock`, commit, push and tag that commit with the matching `vX.Y.Z`. [Release](.github/workflows/release.yml) repeats CI, builds the pinned Linux image, runs an offline smoke test as a non-root user, publishes the image to GHCR (or attaches a compressed image archive if publication fails), then runs and verifies the historical batch on another runner. Only the final job can publish the release. Assets include the CPython 3.13 Linux x86-64 wheel, CycloneDX Python dependency inventory, image digest, study ZIP and SHA256SUMS.
- **Recovery.** Inspect the failed job and its first failing command. Retry transient archive or registry failures. Investigate checksum changes against the vendor before updating pins. For a code fix, issue a new patch version. To roll back a study, rerun the preceding release digest with its original settings. Avoid overwriting a tag or run directory. A failed downstream job may leave an image in GHCR, so prefer digests listed on completed releases.

## Build journal

1. Create a private repository, isolate Python 3.11–3.13 dependencies with uv and define the C++20 build contract. Use UTC sessions, close-time decisions, subsequent-open fills and one reporting currency. No live trading or broker credentials.
2. Validate synchronized daily OHLCV panels, round-trip them through DuckDB and compressed Parquet, then compile a pybind11 C++20 return and drawdown kernel. Compare non-contiguous inputs with an independent NumPy calculation and reject invalid paths.
3. Pin 72 vendor SHA-256 values for BTCUSDT and ETHUSDT. Verify each ZIP before parsing, enforce the full 2022–2024 UTC calendar and refuse a modified cache. The local import produced 2,192 instrument sessions.
4. Add immutable close snapshots, next-open day orders, volume and cash caps, costs and a permanent drawdown lock. Reconcile each close twice, from instrument PnL and from realized plus unrealized PnL. Exercise opening gaps, partial liquidation and future-data shocks.
5. Roll a fixed training window forward, reserve a gap, select by net training Sharpe and carry one out-of-sample account across refits. Add sample volatility, drawdown duration, Sortino, historical tail losses, a passive comparison and a doubled-cost replay.
6. Gate pushes and pull requests with Ruff and compiled-extension tests on Ubuntu (Python 3.11 and 3.13) and Windows (3.13). Pin the GitHub Actions by commit and give validation read-only permissions.
7. Package the CLI and a self-contained HTML report. Stage each run in a temporary directory, record versions and file hashes, and verify the exported accounting and order chronology before publication.
8. Build a versioned non-root Docker image, validate it offline, push it to GHCR and replay the historical study on a separate hosted runner by digest. Require a second offline verification before releasing the wheel, dependency SBOM, image reference, checksums and research archive.
9. Independently rebuild cash and units from fills, confirm every execution used the next session and lagged volume, and reprice costs from the market panel. Test a changed fill even after rewriting its file checksum. Label the passive portfolio stop explicitly.
10. Run the full workstation study and inspect the risk lock, per-symbol PnL and benchmark. Document execution assumptions, reproducible commands, the complete toolchain and recovery procedures.
11. The v1.0.0 gate caught two missing blank lines in the README Python example before publication. Format the entire tree including Markdown, rerun the checks and cut v1.0.1 without changing the simulation.
12. The v1.0.1 Linux container passed its offline smoke test but GHCR denied manifest publication. Use a single-platform image with a checksum-verified release archive fallback. Run the same independent cloud replay for either delivery path.
13. Release [v1.0.2](https://github.com/heytt-satra/quant-ledger/releases/tag/v1.0.2) from commit `c11016f`. Publish the Linux CPython 3.13 wheel, SBOM and immutable image reference. Pull the image on another runner, execute the 72-archive study under resource limits and verify it offline. Attach the study ZIP and checksums.
14. Build the Windows x64 CPython 3.13 wheel from the same revision. Install it into an isolated environment, replay the same settings and verify the downloaded Linux bundle. Compare all 11 tables with relative tolerance 1e-10 and absolute tolerance 1e-7. The input Parquet SHA-256 matched exactly. The packaged archive lists used different line endings, so their file hashes differ. All 72 vendor entries matched. Attach the Windows wheel and its separate checksum, then exercise the on-demand workflow with a fresh demo run.

### Release references

- The [study archive](https://github.com/heytt-satra/quant-ledger/releases/download/v1.0.2/historical.zip) has SHA-256 `ce905f74796fa5a8fba9e29f5787e29c212c61231ba93a767ef8d094c90cf768`.
- The image is `ghcr.io/heytt-satra/quant-ledger@sha256:68c4387813b8d7d6f1d13aaeb40b675caa370036fcbcb2c1689f77a80cea7624`. Use the portion beginning with `sha256:` in Cloud replay.
- On Windows x64 or compatible Linux x86-64 with CPython 3.13, download the matching wheel from the release, check its SHA-256 against `SHA256SUMS-Windows` or `SHA256SUMS` and install it in a clean virtual environment. For example, on Windows run `python -m pip install .\quant_ledger-1.0.2-cp313-cp313-win_amd64.whl`. Then run `quant-ledger verify study` from the extracted archive directory. For other Python versions, use the source installation above.
