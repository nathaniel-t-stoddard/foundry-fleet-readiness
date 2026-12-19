"""Reproducible benchmarks; writes docs/benchmarks.md. Every figure in the README comes from here.

    make bench        # = fleet-bench (needs Postgres with the default 400-asset world indexed)

1. Pipeline: full + incremental build time and throughput at several fleet sizes.
2. Ontology API: p50/p95 latency of common calls (in-process ASGI, warm cache).
3. Transfer optimizer: MILP vs greedy on the seeded world, and on 300 randomized scarcity instances.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import platform
import random
import statistics
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.config import REPO_ROOT
from app.domain.optimizer import Demand, greedy_plan, optimize_plan
from app.pipeline_local import build_world


def _pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, round(q * (len(s) - 1)))]


def bench_pipeline(sizes: list[int], repeats: int = 3) -> list[dict[str, Any]]:
    """Median of ``repeats`` fresh builds per size, after one discarded warm-up build (imports,
    Polars thread pool), so the smallest size is not charged for one-time start-up cost."""
    with tempfile.TemporaryDirectory() as tmp:
        build_world(Path(tmp) / "raw", Path(tmp) / "foundry", assets=50, seed=7)
    out = []
    for n in sizes:
        samples: list[tuple[float, float, float]] = []
        for _ in range(repeats):
            with tempfile.TemporaryDirectory() as tmp:
                started = time.perf_counter()
                store, reports = build_world(Path(tmp) / "raw", Path(tmp) / "foundry", assets=n, seed=7)
                total = time.perf_counter() - started
                full, incr = reports
                rows_in = sum(r.rows_in for r in full.runs)
                samples.append((sum(r.duration_ms for r in full.runs), sum(r.duration_ms for r in incr.runs), total))
                work_orders = store.read("/FleetReadiness/clean/work_orders_current").height
                telemetry = store.read("/FleetReadiness/clean/telemetry_daily").height
                transforms = len(full.runs)
        full_ms, incr_ms, total = (statistics.median(col) for col in zip(*samples, strict=True))
        out.append(
            {
                "assets": n,
                "workOrders": work_orders,
                "telemetryRows": telemetry,
                "transforms": transforms,
                "rowsProcessed": rows_in,
                "fullBuildSeconds": round(full_ms / 1000, 2),
                "incrementalBuildSeconds": round(incr_ms / 1000, 2),
                "rowsPerSecond": round(rows_in / (full_ms / 1000)),
                "endToEndSeconds": round(total, 1),
            }
        )
        print("pipeline", out[-1])
    return out


def _postgres_host() -> str:
    """Describe where Postgres ran: the Docker engine's CPU and memory when available."""
    import subprocess

    try:
        info = subprocess.run(
            ["docker", "info", "--format", "{{.NCPU}} {{.MemTotal}} {{.OperatingSystem}}"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.split(maxsplit=2)
        return f"Postgres 16 in Docker ({info[2].strip()}, {info[0]} vCPU / {int(info[1]) / 2**30:.0f} GB)"
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return "Postgres 16"


async def bench_api(requests_per_call: int) -> list[dict[str, Any]]:
    from app.llm.clients import ScriptedClient
    from app.main import create_app
    from app.ontology.registry import get_ontology
    from app.services.copilot import Copilot

    app = create_app()
    app.state.copilot = Copilot(ScriptedClient([]), get_ontology(), "bench")
    calls: list[tuple[str, str, str, dict[str, Any] | None]] = [
        (
            "search 50 NMCS assets",
            "POST",
            "/api/v2/ontology/objects/Asset/search",
            {"where": {"readinessStatus": "NMCS"}, "orderBy": {"missionPriorityWeight": "desc"}, "pageSize": 50},
        ),
        (
            "filter open work orders (7.9k objects)",
            "POST",
            "/api/v2/ontology/objects/WorkOrder/search",
            {"where": {"isOpen": True, "priority": {"$lte": 2}}, "pageSize": 100},
        ),
        (
            "aggregate status x depot",
            "POST",
            "/api/v2/ontology/objects/Asset/aggregate",
            {
                "groupBy": ["depotId", "readinessStatus"],
                "metrics": [{"op": "count"}, {"op": "avg", "property": "readinessScore"}],
            },
        ),
        ("get object", "GET", "/api/v2/ontology/objects/Asset/RW-60-0001", None),
        ("link traversal asset->workOrders", "GET", "/api/v2/ontology/objects/Asset/RW-60-0001/links/workOrders", None),
        ("function fleetReadinessByDepot", "POST", "/api/v2/ontology/functions/fleetReadinessByDepot/execute", {}),
        (
            "function recommendPartTransfers (MILP)",
            "POST",
            "/api/v2/ontology/functions/recommendPartTransfers/execute",
            {"parameters": {"horizonHours": 48}},
        ),
    ]
    results = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://bench") as client:
        token = (await client.post("/api/auth/token", json={"persona": "analyst"})).json()["accessToken"]
        headers = {"Authorization": f"Bearer {token}"}
        for name, method, url, body in calls:
            for _ in range(3):  # warm up
                await client.request(method, url, json=body, headers=headers)
            samples = []
            for _ in range(requests_per_call):
                started = time.perf_counter()
                r = await client.request(method, url, json=body, headers=headers)
                samples.append((time.perf_counter() - started) * 1000)
                r.raise_for_status()
            results.append(
                {
                    "call": name,
                    "n": requests_per_call,
                    "p50Ms": round(_pct(samples, 0.5), 1),
                    "p95Ms": round(_pct(samples, 0.95), 1),
                }
            )
            print("api", results[-1])
    from app.db.session import get_engine

    await get_engine().dispose()
    return results


async def bench_optimizer_seeded() -> list[dict[str, Any]]:
    from app.db.session import get_engine, get_sessionmaker
    from app.ontology.registry import get_ontology
    from app.ontology.store import ObjectStore
    from app.services.functions import load_transfer_problem

    async with get_sessionmaker()() as session:
        demands, available, lanes = await load_transfer_problem(ObjectStore(session, get_ontology()))
    await get_engine().dispose()
    rows = []
    for horizon in (24, 48, 72):
        m = optimize_plan(demands, available, lanes, horizon)
        g = greedy_plan(demands, available, lanes, horizon)
        rows.append(
            {
                "horizonHours": horizon,
                "nmcsAssets": len(demands),
                "milpRestored": m.restored_count,
                "greedyRestored": g.restored_count,
                "milpValue": m.weighted_value,
                "greedyValue": g.weighted_value,
                "solveMs": m.solve_ms,
            }
        )
        print("optimizer-seeded", rows[-1])
    return rows


def bench_optimizer_random(n: int) -> dict[str, Any]:
    """Randomized instances with scarce, multi-part demand (the regime where planning matters)."""
    rng = random.Random(2026)
    depots = ["TAC", "SAT", "CBG", "FAY", "COS", "KIL"]
    lanes = {(a, b): rng.uniform(8, 90) for a in depots for b in depots if a != b}
    gains, solve_ms, strictly_better = [], [], 0
    for _ in range(n):
        parts = [f"P{i}" for i in range(rng.randint(4, 12))]
        demands = [
            Demand(
                f"A{i}",
                rng.choice(depots),
                round(rng.choice([1.0, 1.0, 1.5, 2.0, 2.5]), 1),
                {p: rng.randint(1, 2) for p in rng.sample(parts, rng.randint(1, 3))},
            )
            for i in range(rng.randint(10, 40))
        ]
        available = {(d, p): (rng.randint(1, 3) if rng.random() < 0.3 else 0) for d in depots for p in parts}
        horizon = rng.choice([24, 48, 72])
        m = optimize_plan(demands, available, lanes, horizon)
        g = greedy_plan(demands, available, lanes, horizon)
        solve_ms.append(m.solve_ms)
        if g.weighted_value > 0:
            gains.append((m.weighted_value - g.weighted_value) / g.weighted_value)
        strictly_better += m.weighted_value > g.weighted_value + 1e-9
        assert m.weighted_value >= g.weighted_value - 1e-9
    out = {
        "instances": n,
        "meanValueGainPct": round(100 * statistics.mean(gains), 1),
        "p90ValueGainPct": round(100 * _pct(gains, 0.9), 1),
        "maxValueGainPct": round(100 * max(gains), 1),
        "instancesMilpStrictlyBetterPct": round(100 * strictly_better / n, 1),
        "solveMsP50": round(_pct(solve_ms, 0.5), 1),
        "solveMsP95": round(_pct(solve_ms, 0.95), 1),
    }
    print("optimizer-random", out)
    return out


def _table(rows: list[dict[str, Any]]) -> str:
    keys = list(rows[0])
    lines = ["| " + " | ".join(keys) + " |", "|" + "---|" * len(keys)]
    lines += ["| " + " | ".join(f"{r[k]:,}" if isinstance(r[k], int) else str(r[k]) for k in keys) + " |" for r in rows]
    return "\n".join(lines)


def write_report(
    path: Path,
    pipeline: list[dict[str, Any]],
    api: list[dict[str, Any]],
    seeded: list[dict[str, Any]],
    random_opt: dict[str, Any],
    cmd: str,
) -> None:
    hw = (
        f"{platform.machine()}, {platform.system()} {platform.release()}, {os.cpu_count()} logical CPUs, "
        f"Python {platform.python_version()}"
    )
    eval_note = "See [eval/README.md](eval/README.md) for copilot evaluation results."
    path.write_text(f"""# Benchmarks

Generated by `{cmd}` on {datetime.now(UTC):%Y-%m-%d %H:%M} UTC.
Hardware: {hw}. {_postgres_host()}. All data is synthetic
(`data/generators/generate.py`, seed 7).

## 1. Pipeline (Foundry transforms on the local runtime)

Full build = all {pipeline[0]["transforms"]} transforms from raw extracts; incremental = the second sync batch of
work orders appended and the pipeline rebuilt (only `clean_work_order_log` runs incrementally, the rest
recompute from snapshots). Each row is the median of 3 fresh builds after a discarded warm-up build;
seconds are summed transform run time, end-to-end adds data generation and dataset I/O.

{_table(pipeline)}

## 2. Ontology API latency

In-process ASGI client against Postgres with 400 assets / ~7.9k work orders indexed; includes JSON
serialisation and auth, excludes network.

{_table(api)}

## 3. Part-transfer optimizer (MILP vs greedy)

Seeded world (the demo data):

{_table(seeded)}

Randomized scarcity instances (10-40 NMCS assets needing 1-3 parts each, 30% of depot/part cells stocked
with 1-3 units, 6 depots, horizons 24/48/72 h). Greedy = highest mission weight first, nearest stock first,
commit only complete kits. The MILP is exact, so it is never worse than greedy; the question is how much better.

{_table([random_opt])}

On the seeded demo data stock is relatively plentiful and the two planners usually tie; the gap opens when
parts are scarce and assets need several of them at once, which is when planners most need help.

{eval_note}
""")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sizes", default="400,2000,5000")
    ap.add_argument("--requests", type=int, default=60)
    ap.add_argument("--instances", type=int, default=300)
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "docs/benchmarks.md")
    args = ap.parse_args()
    os.environ["RATE_LIMIT_PER_MINUTE"] = "1000000"  # measuring the service, not the limiter
    from app.core.config import get_settings

    get_settings.cache_clear()
    pipeline = bench_pipeline([int(s) for s in args.sizes.split(",")])
    api = asyncio.run(bench_api(args.requests))
    seeded = asyncio.run(bench_optimizer_seeded())
    random_opt = bench_optimizer_random(args.instances)
    write_report(args.out, pipeline, api, seeded, random_opt, "make bench")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
