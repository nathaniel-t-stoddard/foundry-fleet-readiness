"""Ontology backing datasets: one dataset per object type, shaped for Ontology Manager mappings.

Columns are snake_case; ``foundry/ontology/ontology.yaml`` maps each column to a property apiName.
"""

from __future__ import annotations

import math

import polars as pl

from fleet_readiness import paths
from fleet_readiness.utils import normalize as n
from transforms import expectations as E
from transforms.api import Check, Input, LightweightInput, LightweightOutput, Output, transform

GROUND_FREIGHT_KMH = 55.0
HANDLING_HOURS = 6.0


@transform.using(
    out=Output(paths.ONT_DEPOT, checks=[Check(E.primary_key("depot_id"), "pk")]),
    depots=Input(paths.CLEAN_DEPOTS),
)
def ontology_depot(depots: LightweightInput, out: LightweightOutput) -> None:
    out.write_table(depots.polars(lazy=True).rename({"depot_code": "depot_id"}))


@transform.using(
    out=Output(
        paths.ONT_ASSET,
        checks=[
            Check(E.primary_key("asset_id"), "pk"),
            Check(E.col("depot_id").non_null(), "link to depot resolvable"),
        ],
    ),
    readiness=Input(paths.ASSET_READINESS),
)
def ontology_asset(readiness: LightweightInput, out: LightweightOutput) -> None:
    df = readiness.polars(lazy=True).select(
        "asset_id",
        "serial_number",
        "asset_type",
        pl.col("asset_type").replace_strict(n.ASSET_TYPE_NAMES, default="Unknown").alias("asset_type_name"),
        pl.col("depot_code").alias("depot_id"),
        "in_service_date",
        ((pl.col("readiness_as_of").dt.date() - pl.col("in_service_date")).dt.total_days() / 365.25)
        .round(1)
        .alias("age_years"),
        "meter_type",
        "meter_reading",
        "reported_status",
        "readiness_status",
        "status_mismatch",
        "mission_capable",
        "down_since",
        "days_down",
        "open_work_order_count",
        "open_awaiting_parts",
        "awaiting_parts_qty",
        "mtbf_hours",
        "mttr_hours",
        "mtbf_ratio",
        "fault_trend_ratio",
        "pm_overdue_days",
        "op_hours_30d",
        "readiness_score",
        "score_status_base",
        "score_reliability_penalty",
        "score_fault_trend_penalty",
        "score_pm_overdue_penalty",
        "mission_demand_14d",
        "mission_shortfall",
        "mission_priority_weight",
        "last_updated",
    )
    out.write_table(df)


@transform.using(
    out=Output(paths.ONT_WORK_ORDER, checks=[Check(E.primary_key("work_order_id"), "pk")]),
    work_orders=Input(paths.CLEAN_WORK_ORDERS),
)
def ontology_work_order(work_orders: LightweightInput, out: LightweightOutput) -> None:
    wo = work_orders.polars(lazy=True)
    as_of = wo.select(pl.col("ingested_at").max()).collect().item()
    df = wo.rename({"depot_code": "depot_id"}).with_columns(
        ((pl.coalesce(pl.col("closed_at"), pl.lit(as_of)) - pl.col("opened_at")).dt.total_hours() / 24.0)
        .round(1)
        .alias("age_days"),
        pl.lit(None, dtype=pl.String).alias("notes"),
    )
    out.write_table(df)


@transform.using(
    out=Output(paths.ONT_PART, checks=[Check(E.primary_key("part_number"), "pk")]),
    parts=Input(paths.CLEAN_PARTS),
)
def ontology_part(parts: LightweightInput, out: LightweightOutput) -> None:
    out.write_table(parts.polars(lazy=True))


@transform.using(
    out=Output(
        paths.ONT_INVENTORY_POSITION,
        checks=[
            Check(E.primary_key("position_id"), "pk"),
            Check(E.col("qty_available").gte(0), "available never negative"),
        ],
    ),
    inventory=Input(paths.CLEAN_INVENTORY),
)
def ontology_inventory_position(inventory: LightweightInput, out: LightweightOutput) -> None:
    df = (
        inventory.polars(lazy=True)
        .rename({"depot_code": "depot_id"})
        .with_columns(
            pl.concat_str([pl.col("depot_id"), pl.col("part_number")], separator="|").alias("position_id"),
            (pl.col("qty_on_hand") - pl.col("qty_reserved")).clip(lower_bound=0).alias("qty_available"),
        )
        .with_columns((pl.col("qty_available") < pl.col("reorder_point")).alias("below_reorder_point"))
    )
    out.write_table(df)


@transform.using(
    out=Output(paths.ONT_MISSION, checks=[Check(E.primary_key("mission_id"), "pk")]),
    missions=Input(paths.CLEAN_MISSIONS),
    readiness=Input(paths.ASSET_READINESS),
)
def ontology_mission(missions: LightweightInput, readiness: LightweightInput, out: LightweightOutput) -> None:
    supply = (
        readiness.polars(lazy=True)
        .group_by("depot_code", "asset_type")
        .agg(pl.col("mission_capable").sum().cast(pl.Int32).alias("mc_available"))
    )
    df = (
        missions.polars(lazy=True)
        .join(
            supply,
            left_on=["depot_code", "asset_type_required"],
            right_on=["depot_code", "asset_type"],
            how="left",
        )
        .with_columns(pl.col("mc_available").fill_null(0))
        .with_columns(
            (pl.col("qty_required") - pl.col("mc_available")).clip(lower_bound=0).alias("shortfall"),
        )
        .rename({"depot_code": "depot_id"})
        .sort("start_at")
    )
    out.write_table(df)


@transform.using(
    out=Output(paths.ONT_TECHNICIAN, checks=[Check(E.primary_key("technician_id"), "pk")]),
    technicians=Input(paths.CLEAN_TECHNICIANS),
    work_orders=Input(paths.CLEAN_WORK_ORDERS),
)
def ontology_technician(technicians: LightweightInput, work_orders: LightweightInput, out: LightweightOutput) -> None:
    load = (
        work_orders.polars(lazy=True)
        .filter(pl.col("is_open") & pl.col("technician_id").is_not_null())
        .group_by("technician_id")
        .agg(pl.len().cast(pl.Int32).alias("open_assignments"))
    )
    df = (
        technicians.polars(lazy=True)
        .join(load, on="technician_id", how="left")
        .with_columns(pl.col("open_assignments").fill_null(0))
        .rename({"depot_code": "depot_id"})
    )
    out.write_table(df)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, l1, p2, l2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin((l2 - l1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


@transform.using(
    out=Output(paths.ONT_TRANSFER_LANE, checks=[Check(E.primary_key("lane_id"), "pk")]),
    depots=Input(paths.CLEAN_DEPOTS),
)
def ontology_transfer_lane(depots: LightweightInput, out: LightweightOutput) -> None:
    """Depot-to-depot ground freight lanes (great-circle distance x1.25 road factor)."""
    d = depots.polars().select("depot_code", "latitude", "longitude").rows()
    rows = []
    for o_code, o_lat, o_lon in d:
        for t_code, t_lat, t_lon in d:
            if o_code == t_code:
                continue
            km = round(_haversine_km(o_lat, o_lon, t_lat, t_lon) * 1.25, 1)
            rows.append(
                {
                    "lane_id": f"{o_code}->{t_code}",
                    "origin_depot_id": o_code,
                    "destination_depot_id": t_code,
                    "distance_km": km,
                    "transit_hours": round(HANDLING_HOURS + km / GROUND_FREIGHT_KMH, 1),
                }
            )
    out.write_table(pl.DataFrame(rows))


@transform.using(out=Output(paths.ONT_PART_TRANSFER), depots=Input(paths.CLEAN_DEPOTS))
def ontology_part_transfer(depots: LightweightInput, out: LightweightOutput) -> None:
    """Empty backing dataset: PartTransfer objects are created only by the TransferPart action."""
    out.write_table(
        pl.DataFrame(
            schema={
                "transfer_id": pl.String,
                "part_number": pl.String,
                "origin_depot_id": pl.String,
                "destination_depot_id": pl.String,
                "quantity": pl.Int32,
                "work_order_id": pl.String,
                "status": pl.String,
                "requested_by": pl.String,
                "requested_at": pl.Datetime("us"),
                "eta": pl.Datetime("us"),
                "received_at": pl.Datetime("us"),
            }
        )
    )
