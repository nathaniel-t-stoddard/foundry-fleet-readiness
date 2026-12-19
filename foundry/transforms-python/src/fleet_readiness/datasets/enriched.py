"""Derived analytics: asset health features and the readiness roll-up that backs the Asset object."""

from __future__ import annotations

import polars as pl

from fleet_readiness import paths
from fleet_readiness.utils import normalize as n
from fleet_readiness.utils.readiness import (
    OPEN_STATUSES,
    SUPPLY_HOLD_STATUSES,
    derive_status_expr,
    readiness_score_exprs,
)
from transforms import expectations as E
from transforms.api import Check, Input, LightweightInput, LightweightOutput, Output, transform

MISSION_LOOKAHEAD_DAYS = 14


@transform.using(
    out=Output(paths.ASSET_HEALTH, checks=[Check(E.primary_key("asset_id"), "one row per asset")]),
    assets=Input(paths.CLEAN_ASSETS),
    telemetry=Input(paths.CLEAN_TELEMETRY),
    work_orders=Input(paths.CLEAN_WORK_ORDERS),
)
def asset_health_features(
    assets: LightweightInput, telemetry: LightweightInput, work_orders: LightweightInput, out: LightweightOutput
) -> None:
    tel = telemetry.polars(lazy=True)
    as_of = tel.select(pl.col("date").max()).collect().item()
    recent = pl.col("date") > pl.lit(as_of) - pl.duration(days=30)
    tel_feats = (
        tel.group_by("asset_id")
        .agg(
            # Rounded: parallel float sums differ in the last bits between runs, and later rounding
            # (MTBF to 0.1 h) would turn that noise into visible, non-reproducible differences.
            pl.col("operating_hours").sum().round(6).alias("op_hours_180d"),
            pl.col("operating_hours").filter(recent).sum().round(6).alias("op_hours_30d"),
            pl.col("operating_hours").filter(~recent).sum().round(6).alias("op_hours_baseline"),
            pl.col("fault_events").filter(recent).sum().alias("faults_30d"),
            pl.col("fault_events").filter(~recent).sum().alias("faults_baseline"),
            pl.col("vibration_rms").filter(recent).mean().round(6).alias("vibration_30d"),
            pl.col("vibration_rms").filter(~recent).mean().round(6).alias("vibration_baseline"),
        )
        .with_columns(
            (pl.col("faults_30d") / pl.col("op_hours_30d").clip(lower_bound=1.0)).alias("fault_rate_30d"),
            (pl.col("faults_baseline") / pl.col("op_hours_baseline").clip(lower_bound=1.0)).alias(
                "fault_rate_baseline"
            ),
        )
        .with_columns(
            pl.when(pl.col("fault_rate_baseline") > 0)
            .then(pl.col("fault_rate_30d") / pl.col("fault_rate_baseline"))
            .when(pl.col("fault_rate_30d") > 0)
            .then(pl.lit(2.0))
            .otherwise(pl.lit(1.0))
            .round(3)
            .alias("fault_trend_ratio")
        )
    )

    wo = work_orders.polars(lazy=True)
    window_start = pl.lit(as_of).cast(pl.Datetime("us")) - pl.duration(days=180)
    corrective = wo.filter(pl.col("work_order_type") == "corrective")
    failures = (
        corrective.filter(pl.col("opened_at") >= window_start).group_by("asset_id").agg(pl.len().alias("failures_180d"))
    )
    mttr = (
        corrective.filter(pl.col("closed_at").is_not_null())
        .group_by("asset_id")
        .agg(
            ((pl.col("closed_at") - pl.col("opened_at")).dt.total_minutes() / 60.0).mean().round(1).alias("mttr_hours")
        )
    )
    last_pm = (
        wo.filter((pl.col("work_order_type") == "preventive") & pl.col("closed_at").is_not_null())
        .group_by("asset_id")
        .agg(pl.col("closed_at").max().alias("last_pm_at"))
    )

    pm_interval = pl.col("asset_type").replace_strict(n.PM_INTERVAL_DAYS, default=90, return_dtype=pl.Int64)
    df = (
        assets.polars(lazy=True)
        .select("asset_id", "asset_type")
        .join(tel_feats, on="asset_id", how="left")
        .join(failures, on="asset_id", how="left")
        .join(mttr, on="asset_id", how="left")
        .join(last_pm, on="asset_id", how="left")
        .with_columns(
            pl.col("failures_180d").fill_null(0),
            (pl.col("op_hours_180d").fill_null(0.0) / pl.col("failures_180d").fill_null(0).clip(lower_bound=1))
            .round(1)
            .alias("mtbf_hours"),
            ((pl.lit(as_of).cast(pl.Datetime("us")) - pl.col("last_pm_at")).dt.total_days() - pm_interval)
            .clip(lower_bound=0)
            .fill_null(0)
            .cast(pl.Float64)
            .alias("pm_overdue_days"),
        )
        .with_columns(
            (pl.col("mtbf_hours") / pl.col("mtbf_hours").median().over("asset_type").clip(lower_bound=1.0))
            .round(3)
            .alias("mtbf_ratio")
        )
        .with_columns(pl.lit(as_of).alias("features_as_of"))
    )
    out.write_table(df)


@transform.using(
    out=Output(
        paths.ASSET_READINESS,
        checks=[
            Check(E.primary_key("asset_id"), "one row per asset"),
            Check(E.col("readiness_status").is_in(["FMC", "PMC", "NMCM", "NMCS"]), "valid status"),
            Check(E.col("readiness_score").gte(0), "score lower bound"),
            Check(E.col("readiness_score").lte(100), "score upper bound"),
        ],
    ),
    assets=Input(paths.CLEAN_ASSETS),
    work_orders=Input(paths.CLEAN_WORK_ORDERS),
    health=Input(paths.ASSET_HEALTH),
    missions=Input(paths.CLEAN_MISSIONS),
)
def asset_readiness(
    assets: LightweightInput,
    work_orders: LightweightInput,
    health: LightweightInput,
    missions: LightweightInput,
    out: LightweightOutput,
) -> None:
    wo = work_orders.polars(lazy=True)
    as_of = wo.select(pl.col("ingested_at").max()).collect().item()
    open_wo = wo.filter(pl.col("status").is_in(OPEN_STATUSES))
    corrective = pl.col("work_order_type") == "corrective"
    supply_hold = pl.col("status").is_in(SUPPLY_HOLD_STATUSES)
    grounding_maint = corrective & (
        (pl.col("priority") == 1) | ((pl.col("priority") == 2) & (pl.col("status") == "in_work"))
    )
    wo_agg = open_wo.group_by("asset_id").agg(
        pl.len().alias("open_work_order_count"),
        supply_hold.sum().alias("open_awaiting_parts"),
        grounding_maint.sum().alias("open_grounding_maint"),
        corrective.sum().alias("open_corrective"),
        pl.col("awaiting_qty").filter(supply_hold).sum().alias("awaiting_parts_qty"),
        pl.col("opened_at").filter(supply_hold | grounding_maint).min().alias("down_since"),
    )

    base = (
        assets.polars(lazy=True)
        .join(wo_agg, on="asset_id", how="left")
        .with_columns(
            pl.col(
                "open_work_order_count",
                "open_awaiting_parts",
                "open_grounding_maint",
                "open_corrective",
                "awaiting_parts_qty",
            ).fill_null(0)
        )
        .with_columns(derive_status_expr().alias("readiness_status"))
        .with_columns(
            pl.col("readiness_status").is_in(["FMC", "PMC"]).alias("mission_capable"),
            (pl.col("reported_status") != pl.col("readiness_status")).fill_null(True).alias("status_mismatch"),
            pl.when(pl.col("readiness_status").is_in(["NMCM", "NMCS"]))
            .then(((pl.lit(as_of) - pl.col("down_since")).dt.total_hours() / 24.0).round(1))
            .otherwise(None)
            .alias("days_down"),
        )
        .join(
            health.polars(lazy=True).select(
                "asset_id",
                "mtbf_hours",
                "mttr_hours",
                "mtbf_ratio",
                "fault_trend_ratio",
                "pm_overdue_days",
                "op_hours_30d",
                "failures_180d",
            ),
            on="asset_id",
            how="left",
        )
    )

    # mission pressure: upcoming demand for this depot/asset type vs mission-capable supply
    upcoming = missions.polars(lazy=True).filter(
        (pl.col("start_at") >= pl.lit(as_of))
        & (pl.col("start_at") < pl.lit(as_of) + pl.duration(days=MISSION_LOOKAHEAD_DAYS))
    )
    demand = upcoming.group_by("depot_code", pl.col("asset_type_required").alias("asset_type")).agg(
        pl.col("qty_required").sum().alias("mission_demand_14d"),
        (pl.col("priority") == 1).any().alias("has_priority_1_mission"),
    )
    supply = base.group_by("depot_code", "asset_type").agg(pl.col("mission_capable").sum().alias("mc_supply"))
    pressure = demand.join(supply, on=["depot_code", "asset_type"], how="left").with_columns(
        (pl.col("mission_demand_14d") - pl.col("mc_supply").fill_null(0)).clip(lower_bound=0).alias("mission_shortfall")
    )
    df = (
        base.join(pressure, on=["depot_code", "asset_type"], how="left")
        .with_columns(
            pl.col("mission_demand_14d", "mission_shortfall").fill_null(0),
            pl.col("has_priority_1_mission").fill_null(False),
        )
        .with_columns(
            (
                1.0
                + 2.0 * (pl.col("mission_shortfall") / pl.col("mission_demand_14d").clip(lower_bound=1)).clip(0.0, 1.0)
                + pl.when(pl.col("has_priority_1_mission")).then(0.5).otherwise(0.0)
            )
            .round(3)
            .alias("mission_priority_weight")
        )
        .with_columns(readiness_score_exprs())
        .with_columns(pl.lit(as_of).alias("readiness_as_of"))
        .drop("mc_supply")
        .sort("asset_id")
    )
    out.write_table(df)
