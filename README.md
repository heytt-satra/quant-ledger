# Quant Ledger

A multi-asset research engine for testing trading rules against historical bars. The design keeps market data, execution, accounting and evaluation separate so each result can be traced back to its inputs.

## Build journal

1. Create a private repository, isolate Python 3.11–3.13 dependencies with uv and define the C++20 build contract. Use UTC sessions, close-time decisions, subsequent-open fills and one reporting currency. No live trading or broker credentials.
2. Validate synchronized daily OHLCV panels, round-trip them through DuckDB and compressed Parquet, then compile a pybind11 C++20 return and drawdown kernel. Compare non-contiguous inputs with an independent NumPy calculation and reject invalid paths.
