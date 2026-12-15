import json

import pytest

from quant_ledger.cli import main, publish, verify
from quant_ledger.data import fixture
from quant_ledger.engine import Config
from quant_ledger.research import Plan


def test_bundle_and_damage(tmp_path):
    path = tmp_path / "run"
    config = tmp_path / "settings.json"
    config.write_text(json.dumps({"plan": {"train": 500, "test": 30, "candidates": [5]}}))
    main(["run", "--demo", "--out", str(path), "--settings", str(config)])
    main(["verify", str(path)])
    assert "Walk-forward performance" in (path / "report.html").read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        main(["run", "--demo", "--out", str(path)])
    (path / "summary.json").write_text("{}")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify(path)


def test_empty_order_bundle(tmp_path):
    bars = fixture(30)
    bars[["open", "high", "low", "close"]] = 100.0
    out = tmp_path / "flat"
    publish(bars, out, Config(), Plan(20, 5, 1, (3,)), "<data>")
    assert "&lt;data&gt;" in (out / "report.html").read_text(encoding="utf-8")
    assert verify(out)["schema"] == 1
