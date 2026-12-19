"""Ontology functions exposed to apps and the copilot (the emulator's "Functions on Objects")."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.domain.optimizer import Demand, Plan, greedy_plan, optimize_plan
from app.ontology.registry import OntologyError
from app.ontology.store import ObjectStore
from fleet_readiness.utils.readiness import readiness_score

STATUSES = ("FMC", "PMC", "NMCM", "NMCS")


async def fn_readiness_score(
    store: ObjectStore, asset_id: str, overrides: dict[str, Any] | None = None
) -> dict[str, Any]:
    asset = await store.get("Asset", asset_id)
    if asset is None:
        raise OntologyError(f"Asset {asset_id!r} not found")
    inputs = {
        "status": asset["readinessStatus"],
        "mtbfRatio": asset.get("mtbfRatio"),
        "faultTrendRatio": asset.get("faultTrendRatio"),
        "pmOverdueDays": asset.get("pmOverdueDays"),
    }
    allowed = set(inputs)
    for k, v in (overrides or {}).items():
        if k not in allowed:
            raise OntologyError(f"Unknown override {k!r}; allowed: {sorted(allowed)}")
        inputs[k] = v
    if inputs["status"] not in STATUSES:
        raise OntologyError(f"status must be one of {STATUSES}")
    b = readiness_score(inputs["status"], inputs["mtbfRatio"], inputs["faultTrendRatio"], inputs["pmOverdueDays"])
    return {
        "assetId": asset_id,
        "inputs": inputs,
        "isWhatIf": bool(overrides),
        "score": b.score,
        "statusBase": b.status_base,
        "reliabilityPenalty": b.reliability_penalty,
        "faultTrendPenalty": b.fault_trend_penalty,
        "pmOverduePenalty": b.pm_overdue_penalty,
    }


async def fn_fleet_readiness_by_depot(store: ObjectStore, asset_type: str | None = None) -> dict[str, Any]:
    where = {"assetType": asset_type} if asset_type else None
    rows = await store.aggregate(
        "Asset",
        where=where,
        group_by=["depotId", "readinessStatus"],
        metrics=[{"op": "count"}, {"op": "avg", "property": "readinessScore"}],
    )
    depots = {d["depotId"]: d for d in (await store.search("Depot", page_size=100)).data}
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        depot_id = r["group"]["depotId"]
        status = r["group"]["readinessStatus"]
        d = out.setdefault(
            depot_id,
            {
                "depotId": depot_id,
                "name": depots.get(depot_id, {}).get("name"),
                "latitude": depots.get(depot_id, {}).get("latitude"),
                "longitude": depots.get(depot_id, {}).get("longitude"),
                "total": 0,
                **{s: 0 for s in STATUSES},
                "_score_sum": 0.0,
            },
        )
        d[status] += r["$count"]
        d["total"] += r["$count"]
        d["_score_sum"] += (r.get("avg:readinessScore") or 0.0) * r["$count"]
    result = []
    for d in sorted(out.values(), key=lambda x: x["depotId"]):
        total = d["total"] or 1
        result.append(
            {
                **{k: v for k, v in d.items() if k != "_score_sum"},
                "missionCapableRate": round((d["FMC"] + d["PMC"]) / total, 4),
                "avgReadinessScore": round(d.pop("_score_sum") / total, 1),
            }
        )
    fleet_total = sum(d["total"] for d in result) or 1
    fleet = {s: sum(d[s] for d in result) for s in STATUSES}
    return {
        "assetType": asset_type,
        "fleet": {
            "total": fleet_total,
            **fleet,
            "missionCapableRate": round((fleet["FMC"] + fleet["PMC"]) / fleet_total, 4),
        },
        "depots": result,
    }


async def load_transfer_problem(
    store: ObjectStore,
) -> tuple[list[Demand], dict[tuple[str, str], int], dict[tuple[str, str], float]]:
    wos = (await store.search("WorkOrder", where={"status": "awaiting_parts"}, page_size=1000)).data
    assets = await store.get_many("Asset", sorted({w["assetId"] for w in wos}))
    by_asset: dict[str, dict[str, Any]] = {}
    for w in wos:
        part, qty = w.get("awaitingPartNumber"), int(w.get("awaitingQty") or 1)
        if not part or w["assetId"] not in assets:
            continue
        a = assets[w["assetId"]]
        entry = by_asset.setdefault(
            w["assetId"],
            {
                "depot": a["depotId"],
                "weight": a.get("missionPriorityWeight") or 1.0,
                "parts": defaultdict(int),
                "wos": defaultdict(list),
            },
        )
        entry["parts"][part] += qty
        entry["wos"][part].append((w["workOrderId"], qty))
    demands = [
        Demand(aid, e["depot"], float(e["weight"]), dict(e["parts"]), {p: list(v) for p, v in e["wos"].items()})
        for aid, e in sorted(by_asset.items())
    ]
    needed_parts = sorted({p for d in demands for p in d.parts})
    available: dict[tuple[str, str], int] = {}
    if needed_parts:
        positions = (
            await store.search("InventoryPosition", where={"partNumber": {"$in": needed_parts}}, page_size=1000)
        ).data
        available = {(p["depotId"], p["partNumber"]): int(p.get("qtyAvailable") or 0) for p in positions}
    lanes = {
        (lane["originDepotId"], lane["destinationDepotId"]): float(lane["transitHours"])
        for lane in (await store.search("TransferLane", page_size=1000)).data
    }
    return demands, available, lanes


def _plan_dict(plan: Plan) -> dict[str, Any]:
    return {
        "method": plan.method,
        "status": plan.status,
        "restoredCount": plan.restored_count,
        "restoredAssets": plan.restored_assets,
        "weightedValue": plan.weighted_value,
        "solveMs": plan.solve_ms,
        "transfers": [
            {
                "partNumber": t.part_number,
                "originDepotId": t.origin,
                "destinationDepotId": t.destination,
                "quantity": t.quantity,
                "transitHours": t.transit_hours,
                "workOrderId": t.work_order_id,
                "assetId": t.asset_id,
            }
            for t in plan.transfers
        ],
    }


async def fn_recommend_part_transfers(store: ObjectStore, horizon_hours: float = 48.0) -> dict[str, Any]:
    if not 1 <= horizon_hours <= 24 * 14:
        raise OntologyError("horizonHours must be between 1 and 336")
    demands, available, lanes = await load_transfer_problem(store)
    optimal = optimize_plan(demands, available, lanes, horizon_hours)
    greedy = greedy_plan(demands, available, lanes, horizon_hours)
    parts = await store.get_many("Part", sorted({t.part_number for t in optimal.transfers}))
    plan = _plan_dict(optimal)
    for t in plan["transfers"]:
        t["nomenclature"] = parts.get(t["partNumber"], {}).get("nomenclature")
    return {
        "horizonHours": horizon_hours,
        "nmcsAssets": len(demands),
        "recommended": plan,
        "baseline": _plan_dict(greedy),
        "improvement": {
            "additionalAssetsRestored": optimal.restored_count - greedy.restored_count,
            "additionalWeightedValue": round(optimal.weighted_value - greedy.weighted_value, 3),
        },
    }


FUNCTIONS: dict[str, dict[str, Any]] = {
    "readinessScore": {
        "description": "Explainable 0-100 readiness score for an asset; pass overrides for what-if analysis.",
        "parameters": {"assetId": "string", "overrides": "object? (status, mtbfRatio, faultTrendRatio, pmOverdueDays)"},
    },
    "fleetReadinessByDepot": {
        "description": "Mission-capable rate and FMC/PMC/NMCM/NMCS counts per depot.",
        "parameters": {"assetType": "string?"},
    },
    "recommendPartTransfers": {
        "description": (
            "Optimal lateral part transfers restoring the most mission-weighted NMCS assets within a horizon, "
            "compared with a greedy baseline."
        ),
        "parameters": {"horizonHours": "number (default 48)"},
    },
}


async def execute_function(store: ObjectStore, name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "readinessScore":
        return await fn_readiness_score(store, str(args.get("assetId", "")), args.get("overrides"))
    if name == "fleetReadinessByDepot":
        return await fn_fleet_readiness_by_depot(store, args.get("assetType"))
    if name == "recommendPartTransfers":
        return await fn_recommend_part_transfers(store, float(args.get("horizonHours", 48)))
    raise OntologyError(f"Unknown function {name!r}")
