from __future__ import annotations

import pytest

from tests.integration.conftest import login

pytestmark = pytest.mark.integration


async def test_auth_required_and_token_tampering_rejected(client):
    assert (await client.post("/api/v2/ontology/objects/Asset/search", json={})).status_code == 401
    headers = await login(client, "analyst")
    token = headers["Authorization"].split()[1]
    forged = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    r = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401
    me = await client.get("/api/auth/me", headers=headers)
    assert me.json()["groups"] == ["analyst"]


async def test_metadata_lists_types_actions_functions(client):
    h = await login(client, "analyst")
    meta = (await client.get("/api/v2/ontology", headers=h)).json()
    assert {o["apiName"] for o in meta["objectTypes"]} >= {"Asset", "WorkOrder", "Depot"}
    assert "transferPart" in {a["apiName"] for a in meta["actionTypes"]}
    assert {f["apiName"] for f in meta["functions"]} == {
        "readinessScore",
        "fleetReadinessByDepot",
        "recommendPartTransfers",
    }


async def test_search_filter_order_select_and_paging(client):
    h = await login(client, "analyst")
    body = {
        "where": {"readinessStatus": {"$in": ["NMCS", "NMCM"]}},
        "orderBy": {"readinessScore": "asc"},
        "pageSize": 5,
        "select": ["assetId", "readinessStatus", "readinessScore"],
    }
    first = (await client.post("/api/v2/ontology/objects/Asset/search", json=body, headers=h)).json()
    assert len(first["data"]) == 5 and first["totalCount"] > 5
    scores = [o["readinessScore"] for o in first["data"]]
    assert scores == sorted(scores)
    assert set(first["data"][0]) == {
        "$apiName",
        "$primaryKey",
        "$title",
        "assetId",
        "readinessStatus",
        "readinessScore",
    }
    second = (
        await client.post(
            "/api/v2/ontology/objects/Asset/search", json={**body, "pageToken": first["nextPageToken"]}, headers=h
        )
    ).json()
    assert not {o["assetId"] for o in first["data"]} & {o["assetId"] for o in second["data"]}


async def test_search_rejects_unknown_property_and_type(client):
    h = await login(client, "analyst")
    r = await client.post("/api/v2/ontology/objects/Asset/search", json={"where": {"bogus": 1}}, headers=h)
    assert r.status_code == 400 and r.json()["errorCode"] == "INVALID_ARGUMENT"
    r = await client.post("/api/v2/ontology/objects/Spaceship/search", json={}, headers=h)
    assert r.status_code == 404


async def test_aggregate_matches_search_counts(client):
    h = await login(client, "analyst")
    agg = (
        await client.post("/api/v2/ontology/objects/Asset/aggregate", json={"groupBy": ["readinessStatus"]}, headers=h)
    ).json()["data"]
    counts = {g["group"]["readinessStatus"]: g["$count"] for g in agg}
    total = (await client.post("/api/v2/ontology/objects/Asset/search", json={"pageSize": 1}, headers=h)).json()
    assert sum(counts.values()) == total["totalCount"] == 120
    nmcs = (
        await client.post(
            "/api/v2/ontology/objects/Asset/search",
            json={"where": {"readinessStatus": "NMCS"}, "pageSize": 1},
            headers=h,
        )
    ).json()
    assert counts["NMCS"] == nmcs["totalCount"]


async def test_links_both_directions(client):
    h = await login(client, "analyst")
    wo = (
        await client.post(
            "/api/v2/ontology/objects/WorkOrder/search",
            json={"where": {"status": "awaiting_parts"}, "pageSize": 1},
            headers=h,
        )
    ).json()["data"][0]
    asset = (await client.get(f"/api/v2/ontology/objects/WorkOrder/{wo['workOrderId']}/links/asset", headers=h)).json()
    assert asset["data"][0]["assetId"] == wo["assetId"]
    back = (
        await client.get(f"/api/v2/ontology/objects/Asset/{wo['assetId']}/links/workOrders?pageSize=500", headers=h)
    ).json()
    assert wo["workOrderId"] in {w["workOrderId"] for w in back["data"]}
    part = (
        await client.get(f"/api/v2/ontology/objects/WorkOrder/{wo['workOrderId']}/links/awaitingPart", headers=h)
    ).json()
    assert part["data"][0]["partNumber"] == wo["awaitingPartNumber"]


async def test_functions(client):
    h = await login(client, "analyst")
    rollup = (await client.post("/api/v2/ontology/functions/fleetReadinessByDepot/execute", json={}, headers=h)).json()
    fleet = rollup["value"]["fleet"]
    assert fleet["total"] == 120
    assert fleet["missionCapableRate"] == pytest.approx((fleet["FMC"] + fleet["PMC"]) / 120, abs=1e-4)
    asset = (await client.post("/api/v2/ontology/objects/Asset/search", json={"pageSize": 1}, headers=h)).json()[
        "data"
    ][0]
    score = (
        await client.post(
            "/api/v2/ontology/functions/readinessScore/execute",
            json={"parameters": {"assetId": asset["assetId"]}},
            headers=h,
        )
    ).json()["value"]
    assert score["score"] == asset["readinessScore"]
    what_if = (
        await client.post(
            "/api/v2/ontology/functions/readinessScore/execute",
            json={"parameters": {"assetId": asset["assetId"], "overrides": {"status": "NMCS"}}},
            headers=h,
        )
    ).json()["value"]
    assert what_if["isWhatIf"] is True
    assert what_if["statusBase"] == 25
    plan = (
        await client.post(
            "/api/v2/ontology/functions/recommendPartTransfers/execute",
            json={"parameters": {"horizonHours": 72}},
            headers=h,
        )
    ).json()["value"]
    assert plan["recommended"]["weightedValue"] >= plan["baseline"]["weightedValue"]
    assert plan["nmcsAssets"] > 0


async def test_health_and_metrics(client):
    assert (await client.get("/health")).json() == {"status": "ok"}
    await client.get("/api/auth/personas")
    metrics = (await client.get("/metrics")).text
    assert "http_requests_total" in metrics and "/api/auth/personas" in metrics


async def test_pipeline_endpoints(client):
    h = await login(client, "analyst")
    builds = (await client.get("/api/pipeline/builds", headers=h)).json()["data"]
    assert len(builds) == 2 and all(b["status"] == "SUCCEEDED" for b in builds)
    lineage = (await client.get("/api/pipeline/lineage", headers=h)).json()
    assert any(n["id"] == "/FleetReadiness/ontology/asset" for n in lineage["nodes"])
    datasets = (await client.get("/api/pipeline/datasets", headers=h)).json()["data"]
    wo_raw = next(d for d in datasets if d["path"] == "/FleetReadiness/raw/cmms_work_orders")
    assert wo_raw["transactions"] == 2


async def test_stored_score_matches_function_for_every_asset(client):
    """The pipeline's stored readinessScore and the readinessScore Function round identically."""
    h = await login(client, "analyst")
    assets = (
        await client.post(
            "/api/v2/ontology/objects/Asset/search",
            json={"pageSize": 500, "select": ["assetId", "readinessScore"]},
            headers=h,
        )
    ).json()["data"]
    assert len(assets) == 120
    mismatches = []
    for a in assets:
        value = (
            await client.post(
                "/api/v2/ontology/functions/readinessScore/execute",
                json={"parameters": {"assetId": a["assetId"]}},
                headers=h,
            )
        ).json()["value"]
        if value["score"] != a["readinessScore"]:
            mismatches.append((a["assetId"], a["readinessScore"], value["score"]))
    assert mismatches == []
