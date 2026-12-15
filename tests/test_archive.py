import pytest

from quant_ledger.archive import _month


def test_corrupt_cache(tmp_path):
    (tmp_path / "bad.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        _month(("bad.zip", "0" * 64), tmp_path)
