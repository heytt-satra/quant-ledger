import json

import duckdb
import pytest

from quant_ledger.cli import publish, sha, verify
from quant_ledger.data import fixture, parquet
from quant_ledger.engine import Config
from quant_ledger.research import Plan


def test_independent_audit_catches_rehashed_corruption(tmp_path):
    out = tmp_path / "run"
    publish(fixture(50), out, Config(), Plan(20, 5, 1, (3,)), "test")
    path = out / "buy_hold_orders.parquet"
    with duckdb.connect() as db:
        orders = db.read_parquet(str(path)).df()
    orders.loc[0, "price"] += 1
    parquet(orders, path)
    manifest = out / "manifest.json"
    obj = json.loads(manifest.read_text())
    obj["files"][path.name] = sha(path)
    manifest.write_text(json.dumps(obj))
    with pytest.raises(AssertionError):
        verify(out)
