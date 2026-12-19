"""Action types: parameter validation, submission criteria, transactional edits and audit.

Mirrors Foundry Action semantics:
  * parameters are typed and validated (object references must resolve);
  * submission criteria gate who can submit and with which values; failures are returned as
    ``VALID``/``INVALID`` evaluations per criterion (what ``$validateOnly`` returns);
  * all edits of one submission commit atomically, and every submission is logged.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import User
from app.db.models import ActionLog
from app.ontology.registry import ActionTypeDef, Ontology, OntologyError, ParameterDef
from app.ontology.store import Edit, ObjectStore
from fleet_readiness.utils.normalize import ASSET_TYPE_SKILL
from fleet_readiness.utils.readiness import OPEN_STATUSES, derive_status, readiness_score

log = structlog.get_logger("actions")


class ActionValidationError(OntologyError):
    def __init__(self, result: ValidationResult) -> None:
        super().__init__("; ".join(result.messages()) or "Action is not valid")
        self.result = result


@dataclass
class ValidationResult:
    parameters: dict[str, dict[str, Any]] = field(default_factory=dict)
    criteria: list[dict[str, Any]] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return all(p["result"] == "VALID" for p in self.parameters.values()) and all(
            c["result"] == "VALID" for c in self.criteria
        )

    def messages(self) -> list[str]:
        return [f"{k}: {v['message']}" for k, v in self.parameters.items() if v["result"] != "VALID"] + [
            c["message"] for c in self.criteria if c["result"] != "VALID"
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "result": "VALID" if self.valid else "INVALID",
            "parameters": self.parameters,
            "submissionCriteria": self.criteria,
        }


@dataclass
class ActionContext:
    store: ObjectStore
    user: User
    params: dict[str, Any]  # raw parameter values (object references as primary keys)
    objects: dict[str, dict[str, Any]]  # resolved object-reference parameters
    edits: list[Edit] = field(default_factory=list)
    now: datetime = field(default_factory=lambda: datetime.now(UTC))


# --- parameter validation -------------------------------------------------------------------


def _check_param(p: ParameterDef, value: Any) -> str | None:
    if value is None or value == "":
        return "is required" if p.required else None
    match p.type:
        case "integer":
            if isinstance(value, bool) or not isinstance(value, int | float) or int(value) != value:
                return "must be an integer"
        case "double":
            if isinstance(value, bool) or not isinstance(value, int | float):
                return "must be a number"
        case "string" | "objectReference":
            if not isinstance(value, str):
                return "must be a string"
    if p.allowed_values is not None and value not in p.allowed_values:
        return f"must be one of {p.allowed_values}"
    if p.min is not None and isinstance(value, int | float) and value < p.min:
        return f"must be ≥ {p.min}"
    if p.max is not None and isinstance(value, int | float) and value > p.max:
        return f"must be ≤ {p.max}"
    if isinstance(value, str):
        if p.min_length is not None and len(value.strip()) < p.min_length:
            return f"must be at least {p.min_length} characters"
        if p.max_length is not None and len(value) > p.max_length:
            return f"must be at most {p.max_length} characters"
    return None


# --- function-backed submission criteria ------------------------------------------------------


async def _part_compatible_with_asset(ctx: ActionContext) -> bool:
    part = ctx.objects.get("awaitingPartNumber")
    return bool(part is None or part["compatibleAssetType"] == ctx.objects["asset"]["assetType"])


async def _sufficient_stock_at_origin(ctx: ActionContext) -> bool:
    pos = await ctx.store.get("InventoryPosition", f"{ctx.params['fromDepot']}|{ctx.params['part']}")
    return bool(pos is not None and int(pos.get("qtyAvailable") or 0) >= int(ctx.params["quantity"]))


async def _work_order_awaits_part_at_destination(ctx: ActionContext) -> bool:
    wo = ctx.objects.get("workOrder")
    if wo is None:
        return True
    return bool(
        wo["status"] == "awaiting_parts"
        and wo["awaitingPartNumber"] == ctx.params["part"]
        and wo["depotId"] == ctx.params["toDepot"]
    )


async def _transfer_in_transit(ctx: ActionContext) -> bool:
    return bool(ctx.objects["transfer"]["status"] == "in_transit")


async def _work_order_not_on_supply_hold(ctx: ActionContext) -> bool:
    return bool(ctx.objects["workOrder"]["status"] in ("open", "in_work"))


async def _technician_qualified(ctx: ActionContext) -> bool:
    wo, tech = ctx.objects["workOrder"], ctx.objects["technician"]
    asset = await ctx.store.get("Asset", wo["assetId"])
    skill = ASSET_TYPE_SKILL.get(asset["assetType"]) if asset else None
    return bool(tech["depotId"] == wo["depotId"] and tech["skill"] == skill and wo["isOpen"])


CRITERIA_FUNCTIONS: dict[str, Callable[[ActionContext], Awaitable[bool]]] = {
    "partCompatibleWithAsset": _part_compatible_with_asset,
    "sufficientStockAtOrigin": _sufficient_stock_at_origin,
    "workOrderAwaitsPartAtDestination": _work_order_awaits_part_at_destination,
    "transferInTransit": _transfer_in_transit,
    "workOrderNotOnSupplyHold": _work_order_not_on_supply_hold,
    "technicianQualified": _technician_qualified,
}


# --- shared edit helpers ----------------------------------------------------------------------


async def _recompute_asset(ctx: ActionContext, asset_id: str) -> None:
    """Re-derive readiness after work-order edits, as the pipeline would on its next build."""
    asset = await ctx.store.get("Asset", asset_id)
    if asset is None:
        return
    open_wos = (
        await ctx.store.search(
            "WorkOrder", where={"assetId": asset_id, "status": {"$in": list(OPEN_STATUSES)}}, page_size=200
        )
    ).data
    status = derive_status(
        [{"work_order_type": w["workOrderType"], "status": w["status"], "priority": w["priority"]} for w in open_wos]
    )
    b = readiness_score(status, asset.get("mtbfRatio"), asset.get("faultTrendRatio"), asset.get("pmOverdueDays"))
    was_capable = asset["readinessStatus"] in ("FMC", "PMC")
    capable = status in ("FMC", "PMC")
    patch: dict[str, Any] = {
        "readinessStatus": status,
        "missionCapable": capable,
        "statusMismatch": asset["reportedStatus"] != status,
        "openWorkOrderCount": len(open_wos),
        "openAwaitingParts": sum(1 for w in open_wos if w["status"] == "awaiting_parts"),
        "awaitingPartsQty": sum(int(w.get("awaitingQty") or 0) for w in open_wos if w["status"] == "awaiting_parts"),
        "readinessScore": b.score,
        "scoreStatusBase": b.status_base,
        "scoreReliabilityPenalty": b.reliability_penalty,
        "scoreFaultTrendPenalty": b.fault_trend_penalty,
        "scorePmOverduePenalty": b.pm_overdue_penalty,
        "lastUpdated": ctx.now,
    }
    if capable:
        patch.update(downSince=None, daysDown=None)
    elif was_capable:
        patch.update(downSince=ctx.now, daysDown=0.0)
    if any(asset.get(k) != v for k, v in patch.items() if k != "lastUpdated"):
        ctx.edits.append(await ctx.store.modify("Asset", asset_id, patch))


async def _adjust_inventory(ctx: ActionContext, depot: str, part: str, delta: int, now: datetime) -> None:
    pk = f"{depot}|{part}"
    pos = await ctx.store.get("InventoryPosition", pk)
    if pos is None:
        if delta < 0:
            raise OntologyError(f"No inventory position {pk}")
        ctx.edits.append(
            await ctx.store.create(
                "InventoryPosition",
                {
                    "positionId": pk,
                    "depotId": depot,
                    "partNumber": part,
                    "qtyOnHand": delta,
                    "qtyReserved": 0,
                    "qtyAvailable": delta,
                    "reorderPoint": 0,
                    "belowReorderPoint": False,
                    "snapshotAt": now,
                },
            )
        )
        return
    on_hand = int(pos["qtyOnHand"] or 0) + delta
    available = int(pos["qtyAvailable"] or 0) + delta
    if available < 0:
        raise OntologyError(f"Inventory at {pk} would go negative")
    ctx.edits.append(
        await ctx.store.modify(
            "InventoryPosition",
            pk,
            {
                "qtyOnHand": on_hand,
                "qtyAvailable": available,
                "belowReorderPoint": available < int(pos.get("reorderPoint") or 0),
                "snapshotAt": now,
            },
        )
    )


# --- handlers ---------------------------------------------------------------------------------


async def create_work_order(ctx: ActionContext) -> dict[str, Any]:
    asset = ctx.objects["asset"]
    part = ctx.objects.get("awaitingPartNumber")
    wo_id = f"WO-A{ctx.now:%y%m%d}-{uuid.uuid4().hex[:6].upper()}"
    status = "awaiting_parts" if part else "open"
    ctx.edits.append(
        await ctx.store.create(
            "WorkOrder",
            {
                "workOrderId": wo_id,
                "assetId": asset["assetId"],
                "depotId": asset["depotId"],
                "workOrderType": ctx.params["workOrderType"],
                "faultCode": ctx.params["faultCode"],
                "priority": ctx.params["priority"],
                "status": status,
                "openedAt": ctx.now,
                "awaitingPartNumber": part["partNumber"] if part else None,
                "awaitingQty": ctx.params.get("awaitingQty") or (1 if part else None),
                "ingestedAt": ctx.now,
                "isOpen": True,
                "isLateArriving": False,
                "ageDays": 0.0,
                "notes": ctx.params.get("notes"),
            },
        )
    )
    await _recompute_asset(ctx, asset["assetId"])
    return {"workOrderId": wo_id}


async def transfer_part(ctx: ActionContext) -> dict[str, Any]:
    part, origin, dest, qty = (
        ctx.params["part"],
        ctx.params["fromDepot"],
        ctx.params["toDepot"],
        int(ctx.params["quantity"]),
    )
    lane = await ctx.store.get("TransferLane", f"{origin}->{dest}")
    if lane is None:
        raise OntologyError(f"No transfer lane {origin}->{dest}")
    await _adjust_inventory(ctx, origin, part, -qty, ctx.now)
    transfer_id = f"PT-{ctx.now:%y%m%d}-{uuid.uuid4().hex[:6].upper()}"
    wo = ctx.objects.get("workOrder")
    ctx.edits.append(
        await ctx.store.create(
            "PartTransfer",
            {
                "transferId": transfer_id,
                "partNumber": part,
                "originDepotId": origin,
                "destinationDepotId": dest,
                "quantity": qty,
                "workOrderId": wo["workOrderId"] if wo else None,
                "status": "in_transit",
                "requestedBy": ctx.user.username,
                "requestedAt": ctx.now,
                "eta": ctx.now + timedelta(hours=float(lane["transitHours"])),
                "receivedAt": None,
            },
        )
    )
    if wo:
        ctx.edits.append(await ctx.store.modify("WorkOrder", wo["workOrderId"], {"status": "parts_in_transit"}))
        await _recompute_asset(ctx, wo["assetId"])
    return {"transferId": transfer_id, "eta": (ctx.now + timedelta(hours=float(lane["transitHours"]))).isoformat()}


async def receive_part_transfer(ctx: ActionContext) -> dict[str, Any]:
    t = ctx.objects["transfer"]
    ctx.edits.append(
        await ctx.store.modify("PartTransfer", t["transferId"], {"status": "received", "receivedAt": ctx.now})
    )
    wo_id = t.get("workOrderId")
    if wo_id:
        # the part is consumed by the work order on receipt; stock at the destination is unchanged
        wo = await ctx.store.get("WorkOrder", wo_id)
        if wo and wo["status"] == "parts_in_transit":
            ctx.edits.append(await ctx.store.modify("WorkOrder", wo_id, {"status": "in_work"}))
            await _recompute_asset(ctx, wo["assetId"])
    else:
        await _adjust_inventory(ctx, t["destinationDepotId"], t["partNumber"], int(t["quantity"]), ctx.now)
    return {"transferId": t["transferId"]}


async def complete_work_order(ctx: ActionContext) -> dict[str, Any]:
    wo = ctx.objects["workOrder"]
    note = ctx.params.get("notes")
    ctx.edits.append(
        await ctx.store.modify(
            "WorkOrder",
            wo["workOrderId"],
            {
                "status": "closed",
                "closedAt": ctx.now,
                "isOpen": False,
                "laborHours": ctx.params["laborHours"],
                "partUsed": wo.get("awaitingPartNumber"),
                "notes": "\n".join(x for x in (wo.get("notes"), note) if x) or None,
            },
        )
    )
    await _recompute_asset(ctx, wo["assetId"])
    return {"workOrderId": wo["workOrderId"]}


async def assign_technician(ctx: ActionContext) -> dict[str, Any]:
    wo, tech = ctx.objects["workOrder"], ctx.objects["technician"]
    previous = wo.get("technicianId")
    patch: dict[str, Any] = {"technicianId": tech["technicianId"]}
    if wo["status"] == "open":
        patch["status"] = "in_work"
    ctx.edits.append(await ctx.store.modify("WorkOrder", wo["workOrderId"], patch))
    if previous != tech["technicianId"]:
        ctx.edits.append(
            await ctx.store.modify(
                "Technician", tech["technicianId"], {"openAssignments": int(tech.get("openAssignments") or 0) + 1}
            )
        )
        if previous:
            prev = await ctx.store.get("Technician", previous)
            if prev:
                ctx.edits.append(
                    await ctx.store.modify(
                        "Technician", previous, {"openAssignments": max(0, int(prev.get("openAssignments") or 0) - 1)}
                    )
                )
    await _recompute_asset(ctx, wo["assetId"])
    return {"workOrderId": wo["workOrderId"], "technicianId": tech["technicianId"]}


async def update_asset_status(ctx: ActionContext) -> dict[str, Any]:
    asset = ctx.objects["asset"]
    status = ctx.params["reportedStatus"]
    ctx.edits.append(
        await ctx.store.modify(
            "Asset",
            asset["assetId"],
            {"reportedStatus": status, "statusMismatch": status != asset["readinessStatus"], "lastUpdated": ctx.now},
        )
    )
    return {"assetId": asset["assetId"], "reportedStatus": status}


HANDLERS: dict[str, Callable[[ActionContext], Awaitable[dict[str, Any]]]] = {
    "create_work_order": create_work_order,
    "transfer_part": transfer_part,
    "receive_part_transfer": receive_part_transfer,
    "complete_work_order": complete_work_order,
    "assign_technician": assign_technician,
    "update_asset_status": update_asset_status,
}


# --- service ----------------------------------------------------------------------------------


class ActionService:
    def __init__(self, session: AsyncSession, ontology: Ontology) -> None:
        self.session = session
        self.ontology = ontology
        self.store = ObjectStore(session, ontology)

    async def validate(
        self, action: ActionTypeDef, user: User, params: dict[str, Any]
    ) -> tuple[ValidationResult, ActionContext]:
        result = ValidationResult()
        unknown = set(params) - set(action.parameters)
        for name in sorted(unknown):
            result.parameters[name] = {"result": "INVALID", "message": "unknown parameter"}
        objects: dict[str, dict[str, Any]] = {}
        for name, p in action.parameters.items():
            value = params.get(name)
            problem = _check_param(p, value)
            if problem is None and p.type == "objectReference" and value not in (None, ""):
                obj = await self.store.get(p.object_type or "", str(value))
                if obj is None:
                    problem = f"{p.object_type} {value!r} not found"
                else:
                    objects[name] = obj
            result.parameters[name] = {
                "result": "INVALID" if problem else "VALID",
                "message": problem or "",
                "required": p.required,
            }
        ctx = ActionContext(self.store, user, params, objects)
        params_ok = all(v["result"] == "VALID" for v in result.parameters.values())
        for crit in action.submission_criteria:
            kind = crit["condition"]
            if kind == "currentUserInGroup":
                ok = user.in_any(crit["groups"])
            elif kind == "parametersDiffer":
                vals = [params.get(n) for n in crit["parameters"]]
                ok = len(set(map(str, vals))) == len(vals)
            elif kind == "function":
                # function criteria read resolved parameters, so they only run on valid input
                ok = params_ok and await CRITERIA_FUNCTIONS[crit["function"]](ctx)
                if not params_ok:
                    result.criteria.append(
                        {
                            "condition": crit.get("function", kind),
                            "result": "NOT_EVALUATED",
                            "message": crit["message"] + " (fix parameters first)",
                        }
                    )
                    continue
            else:
                raise OntologyError(f"Unknown submission criterion {kind!r}")
            result.criteria.append(
                {
                    "condition": crit.get("function", kind),
                    "result": "VALID" if ok else "INVALID",
                    "message": "" if ok else crit["message"],
                }
            )
        return result, ctx

    async def apply(
        self, action_name: str, user: User, params: dict[str, Any], *, validate_only: bool = False, origin: str = "ui"
    ) -> dict[str, Any]:
        action = self.ontology.action_type(action_name)
        result, ctx = await self.validate(action, user, params)
        if validate_only:
            await self.session.rollback()
            return {"validation": result.to_dict()}
        if not result.valid:
            await self.session.rollback()
            await self._log(action_name, user, params, "REJECTED", [], "; ".join(result.messages()), origin)
            raise ActionValidationError(result)
        try:
            output = await HANDLERS[action.handler](ctx)
            edits = [e.to_dict() for e in ctx.edits]
            self.session.add(
                ActionLog(
                    action_type=action_name,
                    username=user.username,
                    parameters=params,
                    status="APPLIED",
                    edits=edits,
                    origin=origin,
                )
            )
            await self.session.commit()
        except OntologyError as exc:
            await self.session.rollback()
            await self._log(action_name, user, params, "FAILED", [], str(exc), origin)
            raise
        log.info("action_applied", action=action_name, user=user.username, edits=len(edits), origin=origin)
        return {"validation": result.to_dict(), "result": output, "edits": edits}

    async def _log(
        self,
        action: str,
        user: User,
        params: dict[str, Any],
        status: str,
        edits: list[dict[str, Any]],
        message: str,
        origin: str,
    ) -> None:
        self.session.add(
            ActionLog(
                action_type=action,
                username=user.username,
                parameters=params,
                status=status,
                edits=edits,
                message=message,
                origin=origin,
            )
        )
        await self.session.commit()
