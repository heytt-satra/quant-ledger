"""Reproducible, write-once research bundles."""

import argparse
import hashlib
import json
import os
import platform
import tempfile
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

import duckdb
import numpy as np

from .archive import LOCK, historical
from .audit import reconcile
from .data import fixture, parquet, read_bars
from .engine import Config
from .report import NAMES, render
from .research import Plan, walk_forward

TABLES = ("orders", "ledger", "attribution")
REQUIRED = {"bars.parquet", "folds.parquet", "summary.json", "report.html"} | {
    f"{name}_{key}.parquet" for name in NAMES for key in TABLES
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dump(path, obj):
    path.write_text(
        json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
    )


def verify(root: Path):
    manifest = json.loads((root / "manifest.json").read_text())
    if set(manifest["files"]) != REQUIRED or {p.name for p in root.iterdir()} != REQUIRED | {
        "manifest.json"
    }:
        raise ValueError("bundle inventory mismatch")
    for file, digest in manifest["files"].items():
        if sha(root / file) != digest:
            raise ValueError(f"checksum mismatch: {file}")
    bars = read_bars(root / "bars.parquet")
    initial = manifest["config"]["capital"]
    summary = json.loads((root / "summary.json").read_text())
    with duckdb.connect(config={"threads": 2}) as db:
        db.execute("SET TimeZone='UTC'")
        for name in NAMES:

            def table(key, name=name):
                frame = db.read_parquet(str(root / f"{name}_{key}.parquet")).df()
                for col in ("ts", "decision_ts"):
                    if col in frame and len(frame):
                        frame[col] = frame[col].astype("datetime64[ns, UTC]")
                return frame

            book = table("ledger").sort_values("ts")
            attr = table("attribution")
            orders = table("orders")

            def check(a, b):
                np.testing.assert_allclose(a, b, atol=1e-7, rtol=1e-10)

            if not book.ts.is_unique or (
                len(orders) and not (orders.ts > orders.decision_ts).all()
            ):
                raise ValueError("invalid event chronology")
            reconcile(
                bars, book, attr, orders, manifest["config"], 2 if name == "double_cost" else 1
            )
            check(np.diff(np.r_[initial, book.nav]), book.net_pnl)
            check(
                book.nav, book.cash + (attr.quantity * attr.close).groupby(attr.ts).sum().to_numpy()
            )
            check(book.net_pnl, attr.groupby("ts").net_pnl.sum())
            check(book.nav - initial, book.realized_to_date + book.unrealized)
            check(book.net_pnl.sum(), summary[name]["net_pnl"])
            if len(orders):
                check(orders.requested, orders.filled + orders.expired)
                check(orders.fee.sum(), book.fees.sum())
                check(orders.slippage.sum(), book.slippage.sum())
    return manifest


def publish(bars, out: Path, cfg: Config, plan: Plan, source: str):
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    study = walk_forward(bars, cfg, plan)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "run"
        stage.mkdir()
        parquet(bars, stage / "bars.parquet")
        parquet(study.folds, stage / "folds.parquet")
        for name, result in study.runs.items():
            for key in TABLES:
                parquet(getattr(result, key), stage / f"{name}_{key}.parquet")
        dump(stage / "summary.json", study.summary)
        (stage / "report.html").write_text(render(study, cfg.capital, source), encoding="utf-8")
        dump(
            stage / "manifest.json",
            dict(
                schema=1,
                config=asdict(cfg),
                plan=asdict(plan),
                source=source,
                archive_lock=sha(LOCK) if source.startswith("Binance") else None,
                revision=os.getenv("GITHUB_SHA") or os.getenv("QUANT_REVISION"),
                python=platform.python_version(),
                platform=platform.platform(),
                packages={k: version(k) for k in ("quant-ledger", "numpy", "pandas", "duckdb")},
                files={p.name: sha(p) for p in stage.iterdir()},
            ),
        )
        verify(stage)
        stage.rename(out)
    return study.summary


def main(argv=None):
    parser = argparse.ArgumentParser(prog="quant-ledger")
    actions = parser.add_subparsers(dest="task", required=True)
    check = actions.add_parser("verify")
    check.add_argument("run", type=Path)
    run = actions.add_parser("run")
    src = run.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true")
    src.add_argument("--historical", action="store_true")
    src.add_argument("--input", type=Path)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--cache", type=Path, default=Path("data/cache"))
    run.add_argument("--settings", type=Path)
    args = parser.parse_args(argv)
    if args.task == "verify":
        verify(args.run)
        print(f"Verified {args.run}")
        return
    params = json.loads(args.settings.read_text()) if args.settings else {}
    if set(params) - {"config", "plan"}:
        raise ValueError("unexpected settings")
    cfg = Config(**params.get("config", {}))
    plan = Plan(**params.get("plan", {}))
    if args.demo:
        bars, source = fixture(), "Synthetic fixture (seed 17)"
    elif args.historical:
        bars, source = historical(args.cache), "Binance spot · BTCUSDT + ETHUSDT"
    else:
        bars, source = read_bars(args.input), f"Parquet · {args.input.name}"
    print(json.dumps(publish(bars, args.out, cfg, plan, source), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
