"""Action semantics end to end: validation, permissions, atomic edits, derived status, audit."""

from __future__ import annotations

import pytest

from tests.integration.conftest import login

pytestmark = pytest.mark.integration

API = "/api/v2/ontology"


async def _first(client, h, object_type, where, **extra):
    r = await client.post(
        f"{API}/objects/{object_type}/search", json={"where": where, "pageSize": 50, **extra}, headers=h
    )
    return r.json()["data"]


async def _supply_hold_case(client, h):
    """An awaiting-parts work order whose part is in stock at another depot with a lane to it."""
    for wo in await _first(client, h, "WorkOrder", {"status": "awaiting_parts"}):
        positions = await _first(
            client,
            h,
            "InventoryPosition",
            {
                "partNumber": wo["awaitingPartNumber"],
                "qtyAvailable": {"$gte": wo["awaitingQty"]},
                "depotId": {"$ne": wo["depotId"]},
            },
        )
        if positions:
            return wo, positions[0]
    pytest.fail("no transferable supply-hold case in test data")


async def _apply(client, h, action, params, **options):
    return await client.post(f"{API}/actions/{action}/apply", json={"parameters": params, **options}, headers=h)


async def test_transfer_then_receive_restores_work_order_and_updates_asset(client):
    h = await login(client, "planner")
    wo, origin = await _supply_hold_case(client, h)
    asset_before = (await client.get(f"{API}/objects/Asset/{wo['assetId']}", headers=h)).json()
    assert asset_before["readinessStatus"] == "NMCS"
    params = {
        "part": wo["awaitingPartNumber"],
        "fromDepot": origin["depotId"],
        "toDepot": wo["depotId"],
        "quantity": wo["awaitingQty"],
        "workOrder": wo["workOrderId"],
    }

    r = await _apply(client, h, "transferPart", params)
    assert r.status_code == 200, r.text
    out = r.json()
    edited = {(e["objectType"], e["type"]) for e in out["edits"]}
    assert {
        ("InventoryPosition", "modifyObject"),
        ("PartTransfer", "addObject"),
        ("WorkOrder", "modifyObject"),
    } <= edited

    pos_after = (await client.get(f"{API}/objects/InventoryPosition/{origin['positionId']}", headers=h)).json()
    assert pos_after["qtyAvailable"] == origin["qtyAvailable"] - wo["awaitingQty"]
    wo_after = (await client.get(f"{API}/objects/WorkOrder/{wo['workOrderId']}", headers=h)).json()
    assert wo_after["status"] == "parts_in_transit"
    # still NMCS while parts are in transit
    assert (await client.get(f"{API}/objects/Asset/{wo['assetId']}", headers=h)).json()["readinessStatus"] == "NMCS"

    transfer_id = out["result"]["transferId"]
    r = await _apply(client, h, "receivePartTransfer", {"transfer": transfer_id})
    assert r.status_code == 200, r.text
    wo_after = (await client.get(f"{API}/objects/WorkOrder/{wo['workOrderId']}", headers=h)).json()
    assert wo_after["status"] == "in_work"
    asset_after = (await client.get(f"{API}/objects/Asset/{wo['assetId']}", headers=h)).json()
    other_holds = await _first(
        client, h, "WorkOrder", {"assetId": wo["assetId"], "status": {"$in": ["awaiting_parts", "parts_in_transit"]}}
    )
    if not other_holds:
        assert asset_after["readinessStatus"] in ("NMCM", "PMC")
        assert asset_after["readinessScore"] > asset_before["readinessScore"]

    # receiving twice is rejected by the transferInTransit criterion
    r = await _apply(client, h, "receivePartTransfer", {"transfer": transfer_id})
    assert r.status_code == 422
    assert "not in transit" in r.json()["message"]


async def test_validate_only_does_not_mutate(client):
    h = await login(client, "planner")
    wo, origin = await _supply_hold_case(client, h)
    params = {
        "part": wo["awaitingPartNumber"],
        "fromDepot": origin["depotId"],
        "toDepot": wo["depotId"],
        "quantity": wo["awaitingQty"],
        "workOrder": wo["workOrderId"],
    }
    r = await _apply(client, h, "transferPart", params, options={"mode": "VALIDATE_ONLY"})
    assert r.status_code == 200 and r.json()["validation"]["result"] == "VALID"
    pos = (await client.get(f"{API}/objects/InventoryPosition/{origin['positionId']}", headers=h)).json()
    assert pos["qtyAvailable"] == origin["qtyAvailable"]
    log = (await client.get(f"{API}/actions/log", headers=h)).json()["data"]
    assert log == []


async def test_permissions_enforced_by_submission_criteria(client):
    wo, origin = await _supply_hold_case(client, await login(client, "planner"))
    analyst = await login(client, "analyst")
    params = {"part": wo["awaitingPartNumber"], "fromDepot": origin["depotId"], "toDepot": wo["depotId"], "quantity": 1}
    r = await _apply(client, analyst, "transferPart", params)
    assert r.status_code == 422
    body = r.json()
    assert body["errorCode"] == "ACTION_VALIDATION_FAILED"
    assert any(
        c["condition"] == "currentUserInGroup" and c["result"] == "INVALID"
        for c in body["validation"]["submissionCriteria"]
    )
    log = (await client.get(f"{API}/actions/log", headers=analyst)).json()["data"]
    assert log[0]["status"] == "REJECTED" and log[0]["user"] == "analyst"


async def test_parameter_validation_messages(client):
    h = await login(client, "planner")
    r = await _apply(
        client, h, "transferPart", {"part": "nope", "fromDepot": "TAC", "toDepot": "TAC", "quantity": 0, "extra": 1}
    )
    v = r.json()["validation"]
    assert r.status_code == 422
    assert v["parameters"]["part"]["result"] == "INVALID" and "not found" in v["parameters"]["part"]["message"]
    assert v["parameters"]["quantity"]["result"] == "INVALID"
    assert v["parameters"]["extra"]["message"] == "unknown parameter"
    assert any(c["condition"] == "parametersDiffer" and c["result"] == "INVALID" for c in v["submissionCriteria"])


async def test_insufficient_stock_rejected(client):
    h = await login(client, "planner")
    wo, origin = await _supply_hold_case(client, h)
    r = await _apply(
        client,
        h,
        "transferPart",
        {
            "part": wo["awaitingPartNumber"],
            "fromDepot": origin["depotId"],
            "toDepot": wo["depotId"],
            "quantity": origin["qtyAvailable"] + 1,
        },
    )
    assert r.status_code == 422 and "Not enough available stock" in r.json()["message"]


async def test_commander_override_requires_justification_and_role(client):
    commander = await login(client, "commander")
    asset = (await _first(client, commander, "Asset", {"readinessStatus": "FMC"}))[0]
    params = {"asset": asset["assetId"], "reportedStatus": "PMC", "justification": "too short"}
    assert (await _apply(client, commander, "updateAssetStatus", params)).status_code == 422
    params["justification"] = "Hydraulic leak observed on preflight; grounding pending inspection."
    r = await _apply(client, commander, "updateAssetStatus", params)
    assert r.status_code == 200, r.text
    after = (await client.get(f"{API}/objects/Asset/{asset['assetId']}", headers=commander)).json()
    assert after["reportedStatus"] == "PMC" and after["statusMismatch"] is True
    planner = await login(client, "planner")
    assert (await _apply(client, planner, "updateAssetStatus", params)).status_code == 422


async def test_create_assign_complete_lifecycle(client):
    h = await login(client, "planner")
    asset = (await _first(client, h, "Asset", {"readinessStatus": "FMC", "assetType": "MTV-5T"}))[0]
    r = await _apply(
        client,
        h,
        "createWorkOrder",
        {"asset": asset["assetId"], "workOrderType": "corrective", "faultCode": "ENG-OVERHEAT", "priority": 1},
    )
    assert r.status_code == 200, r.text
    wo_id = r.json()["result"]["workOrderId"]
    assert (await client.get(f"{API}/objects/Asset/{asset['assetId']}", headers=h)).json()["readinessStatus"] == "NMCM"

    techs = await _first(client, h, "Technician", {"depotId": asset["depotId"], "skill": "ground"})
    wrong = await _first(client, h, "Technician", {"depotId": {"$ne": asset["depotId"]}})
    assert (
        await _apply(client, h, "assignTechnician", {"workOrder": wo_id, "technician": wrong[0]["technicianId"]})
    ).status_code == 422
    r = await _apply(client, h, "assignTechnician", {"workOrder": wo_id, "technician": techs[0]["technicianId"]})
    assert r.status_code == 200, r.text
    tech_after = (await client.get(f"{API}/objects/Technician/{techs[0]['technicianId']}", headers=h)).json()
    assert tech_after["openAssignments"] == techs[0]["openAssignments"] + 1

    r = await _apply(
        client, h, "completeWorkOrder", {"workOrder": wo_id, "laborHours": 3.5, "notes": "Replaced fan relay."}
    )
    assert r.status_code == 200, r.text
    wo = (await client.get(f"{API}/objects/WorkOrder/{wo_id}", headers=h)).json()
    assert wo["status"] == "closed" and wo["isOpen"] is False and wo["laborHours"] == 3.5
    assert (await client.get(f"{API}/objects/Asset/{asset['assetId']}", headers=h)).json()["readinessStatus"] == "FMC"

    log = (await client.get(f"{API}/actions/log", headers=h)).json()["data"]
    assert [e["actionType"] for e in log if e["status"] == "APPLIED"] == [
        "completeWorkOrder",
        "assignTechnician",
        "createWorkOrder",
    ]


async def test_incompatible_part_rejected(client):
    h = await login(client, "planner")
    asset = (await _first(client, h, "Asset", {"assetType": "RW-60"}))[0]
    part = (await _first(client, h, "Part", {"compatibleAssetType": "GEN-60K"}))[0]
    r = await _apply(
        client,
        h,
        "createWorkOrder",
        {
            "asset": asset["assetId"],
            "workOrderType": "corrective",
            "faultCode": "X",
            "priority": 2,
            "awaitingPartNumber": part["partNumber"],
        },
    )
    assert r.status_code == 422 and "not compatible" in r.json()["message"]
