"""Local end-to-end pipeline run: generate synthetic source extracts, ingest them the way the
source-system syncs would (work orders arrive in two batches), and build every transform.

    fleet-pipeline --assets 400 --seed 7          # used by `make pipeline` and the compose job
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.core.config import REPO_ROOT, get_settings
from fleet_readiness import paths
from fleet_readiness.pipeline import my_pipeline
from foundry_local.cli import _read_file
from foundry_local.runner import Builder, BuildReport
from foundry_local.store import DatasetStore

SOURCES = [
    ("depots", paths.RAW_DEPOTS),
    ("assets", paths.RAW_ASSETS),
    ("technicians", paths.RAW_TECHNICIANS),
    ("parts_catalog", paths.RAW_PARTS),
    ("inventory", paths.RAW_INVENTORY),
    ("telemetry_daily", paths.RAW_TELEMETRY),
    ("missions", paths.RAW_MISSIONS),
]


def generate(raw_dir: Path, assets: int, seed: int) -> dict[str, Any]:
    argv = [
        sys.executable,
        str(REPO_ROOT / "data/generators/generate.py"),
        "--out",
        str(raw_dir),
        "--assets",
        str(assets),
        "--seed",
        str(seed),
    ]
    subprocess.run(argv, check=True, capture_output=True)  # noqa: S603 - fixed argv: this interpreter + repo script
    truth: dict[str, Any] = json.loads((raw_dir / "ground_truth.json").read_text())
    return truth


def build_world(raw_dir: Path, root: Path, assets: int = 400, seed: int = 7) -> tuple[DatasetStore, list[BuildReport]]:
    generate(raw_dir, assets, seed)
    store = DatasetStore(root)
    for name, dataset in SOURCES:
        store.write(dataset, _read_file(raw_dir / f"{name}.csv"))
    builder = Builder(store)
    store.write(paths.RAW_WORK_ORDERS, _read_file(raw_dir / "work_orders_batch1.csv"), mode="modify")
    first = builder.build(my_pipeline)
    store.write(paths.RAW_WORK_ORDERS, _read_file(raw_dir / "work_orders_batch2.csv"), mode="modify")
    second = builder.build(my_pipeline)
    return store, [first, second]


def main() -> None:
    settings = get_settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--assets", type=int, default=400)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--raw", type=Path, default=REPO_ROOT / "data/raw")
    ap.add_argument("--root", type=Path, default=settings.dataset_root)
    args = ap.parse_args()
    if any(args.root.glob("*")):
        sys.exit(f"{args.root} is not empty; remove it first (make clean) for a fresh build")
    _, reports = build_world(args.raw, args.root, args.assets, args.seed)
    for report in reports:
        print(f"build {report.build_id}: {report.status} ({len(report.runs)} transforms)")
        if report.status != "SUCCEEDED":
            sys.exit(1)


if __name__ == "__main__":
    main()
