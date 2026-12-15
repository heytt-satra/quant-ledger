# Quant Ledger

A multi-asset research engine for testing trading rules against historical bars. The design keeps market data, execution, accounting and evaluation separate so each result can be traced back to its inputs.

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
