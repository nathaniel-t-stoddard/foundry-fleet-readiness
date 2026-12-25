"""Unit tests for conformance rules and readiness logic, plus an end-to-end pipeline build that is
validated against the synthetic generator's ground truth."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import polars as pl
import pytest

from fleet_readiness import paths
from fleet_readiness.pipeline import my_pipeline
from fleet_readiness.utils import normalize as n
from fleet_readiness.utils.readiness import derive_status, readiness_score, readiness_score_exprs
from foundry_local.cli import _read_file
from foundry_local.runner import Builder
from foundry_local.store import DatasetStore

REPO = Path(__file__).resolve().parents[3]
VECTORS = json.loads((REPO / "foundry/ontology/test-vectors/readiness.json").read_text())


def test_code_conformance() -> None:
    df = pl.DataFrame(
        {
            "site": ["TAC ", "Tacoma Depot", "jblm-tac", "Colo Springs", "nowhere"],
            "status": ["fmc", "NMC (Supply)", "NMC-M", "Partially Mission Capable", "??"],
            "prio": ["P1", "urgent", "Medium", "deferred", "x"],
            "ts": ["2026-03-04 13:22:00", "03/04/2026 13:22", "2026-03-04T13:22:00Z", "2026-03-04T13:22:00", ""],
        }
    )
    out = df.select(n.depot_code("site"), n.status_code("status"), n.priority("prio"), n.timestamp("ts"))
    assert out["site"].to_list() == ["TAC", "TAC", "TAC", "COS", None]
    assert out["status"].to_list() == ["FMC", "NMCS", "NMCM", "PMC", None]
    assert out["prio"].to_list() == [1, 1, 3, 4, None]
    assert out["ts"].to_list()[:4] == [datetime(2026, 3, 4, 13, 22)] * 4
    assert out["ts"][4] is None


@pytest.mark.parametrize("case", VECTORS["score"], ids=lambda c: c["name"])
def test_readiness_score_vectors_scalar_and_vectorised(case: dict[str, object]) -> None:
    scalar = readiness_score(case["status"], case["mtbfRatio"], case["faultTrendRatio"], case["pmOverdueDays"])
    assert scalar.score == case["expected"]  # exact: a rounding difference is 0.1, but be strict
    df = pl.DataFrame(
        {
            "readiness_status": [case["status"]],
            "mtbf_ratio": [case["mtbfRatio"]],
            "fault_trend_ratio": [case["faultTrendRatio"]],
            "pm_overdue_days": [case["pmOverdueDays"]],
        },
        schema={
            "readiness_status": pl.String,
            "mtbf_ratio": pl.Float64,
            "fault_trend_ratio": pl.Float64,
            "pm_overdue_days": pl.Float64,
        },
    )
    vectorised = df.with_columns(readiness_score_exprs()).row(0, named=True)
    assert vectorised["readiness_score"] == case["expected"]
    assert (
        vectorised["score_reliability_penalty"],
        vectorised["score_fault_trend_penalty"],
        vectorised["score_pm_overdue_penalty"],
    ) == (scalar.reliability_penalty, scalar.fault_trend_penalty, scalar.pm_overdue_penalty)


@pytest.mark.parametrize("case", VECTORS["status"], ids=lambda c: c["name"])
def test_status_vectors(case: dict[str, object]) -> None:
    assert derive_status(case["openWorkOrders"]) == case["expected"]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[DatasetStore, dict[str, object], list[object]]:
    """Generate a small synthetic world, ingest it in two sync batches and build everything."""
    tmp = tmp_path_factory.mktemp("e2e")
    raw = tmp / "raw"
    subprocess.run(  # noqa: S603 - fixed argv: this interpreter + repo script
        [
            sys.executable,
            str(REPO / "data/generators/generate.py"),
            "--out",
            str(raw),
            "--assets",
            "120",
            "--seed",
            "11",
        ],
        check=True,
        capture_output=True,
    )
    store = DatasetStore(tmp / "foundry")
    for src, dst in [
        ("depots", paths.RAW_DEPOTS),
        ("assets", paths.RAW_ASSETS),
        ("technicians", paths.RAW_TECHNICIANS),
        ("parts_catalog", paths.RAW_PARTS),
        ("inventory", paths.RAW_INVENTORY),
        ("telemetry_daily", paths.RAW_TELEMETRY),
        ("missions", paths.RAW_MISSIONS),
    ]:
        store.write(dst, _read_file(raw / f"{src}.csv"))
    builder = Builder(store)
    store.write(paths.RAW_WORK_ORDERS, _read_file(raw / "work_orders_batch1.csv"), mode="modify")
    r1 = builder.build(my_pipeline)
    store.write(paths.RAW_WORK_ORDERS, _read_file(raw / "work_orders_batch2.csv"), mode="modify")
    r2 = builder.build(my_pipeline)
    truth = json.loads((raw / "ground_truth.json").read_text())
    return store, truth, [r1, r2]


def test_builds_succeed_and_second_is_incremental(built: tuple) -> None:  # type: ignore[type-arg]
    _, _, (r1, r2) = built
    assert r1.status == "SUCCEEDED" and r2.status == "SUCCEEDED"
    log_run = next(r for r in r2.runs if r.transform.endswith("clean_work_order_log"))
    assert log_run.incremental is True
    hard_failures = [c for r in r2.runs for c in r.checks if not c.passed and c.on_error == "FAIL"]
    assert hard_failures == []


def test_deduplication_matches_ground_truth(built: tuple) -> None:  # type: ignore[type-arg]
    store, truth, _ = built
    assert store.read(paths.CLEAN_ASSETS).height == truth["assets_unique"]
    assert store.read(paths.CLEAN_WORK_ORDERS).height == truth["work_orders_unique"]


def test_derived_status_matches_ground_truth(built: tuple) -> None:  # type: ignore[type-arg]
    store, truth, _ = built
    assets = store.read(paths.ONT_ASSET).select("asset_id", "readiness_status")
    expected = truth["status_by_asset"]
    wrong = [r for r in assets.iter_rows() if expected[r[0]] != r[1]]
    assert wrong == []
    assert store.read(paths.ONT_ASSET)["status_mismatch"].sum() == truth["reported_status_drift"]


def test_quarantined_telemetry_is_flagged_not_dropped(built: tuple) -> None:  # type: ignore[type-arg]
    store, truth, _ = built
    tel = store.read(paths.CLEAN_TELEMETRY)
    assert tel.filter(pl.col("quality_flag").is_not_null()).height == truth["telemetry_glitch_rows"]
    assert tel["operating_hours"].drop_nulls().is_between(0, 24).all()


def test_ontology_links_resolve(built: tuple) -> None:  # type: ignore[type-arg]
    store, _, _ = built
    depots = set(store.read(paths.ONT_DEPOT)["depot_id"])
    assets = store.read(paths.ONT_ASSET)
    assert set(assets["depot_id"]) <= depots
    wo_assets = set(store.read(paths.ONT_WORK_ORDER)["asset_id"])
    assert wo_assets <= set(assets["asset_id"])
    parts = set(store.read(paths.ONT_PART)["part_number"])
    awaited = set(store.read(paths.ONT_WORK_ORDER)["awaiting_part_number"].drop_nulls())
    assert awaited <= parts
    lanes = store.read(paths.ONT_TRANSFER_LANE)
    assert lanes.height == len(depots) * (len(depots) - 1)


def test_generator_is_reproducible_across_processes(tmp_path: Path) -> None:
    """Same seed, same bytes, even when Python's string hashing (and so set order) differs per process.
    Every benchmark figure depends on this: a set iteration once made inventory differ between runs."""
    import os

    outputs = []
    for hash_seed in ("1", "2"):
        out = tmp_path / f"raw-{hash_seed}"
        subprocess.run(  # noqa: S603 - fixed argv: this interpreter + repo script
            [sys.executable, str(REPO / "data/generators/generate.py"), "--out", str(out), "--assets", "80"],
            check=True,
            capture_output=True,
            env={**os.environ, "PYTHONHASHSEED": hash_seed},
        )
        outputs.append({p.name: p.read_bytes() for p in sorted(out.iterdir())})
    assert outputs[0].keys() == outputs[1].keys()
    assert [name for name in outputs[0] if outputs[0][name] != outputs[1][name]] == []
