"""Operational data: assets, work orders (incremental), inventory and telemetry."""

from __future__ import annotations

import polars as pl

from fleet_readiness import paths
from fleet_readiness.utils import normalize as n
from transforms import expectations as E
from transforms.api import (
    Check,
    Input,
    LightweightContext,
    LightweightInput,
    LightweightOutput,
    Output,
    incremental,
    transform,
)


@transform.using(
    out=Output(
        paths.CLEAN_ASSETS,
        checks=[
            Check(E.primary_key("asset_id"), "asset pk"),
            Check(E.col("depot_code").non_null(), "depot resolved"),
            Check(E.col("depot_code").is_in(n.VALID_DEPOTS), "known depot"),
            Check(E.col("reported_status").is_in(n.VALID_STATUSES), "known status"),
            Check(E.col("reported_status").non_null(), "status resolved", on_error="WARN"),
        ],
    ),
    raw=Input(paths.RAW_ASSETS, checks=[Check(E.count().gt(0), "assets extract not empty")]),
)
def clean_assets(raw: LightweightInput, out: LightweightOutput) -> None:
    """CMMS asset extract: conform codes, then keep the most recently updated row per asset."""
    df = (
        raw.polars(lazy=True)
        .select(
            pl.col("asset_id").str.strip_chars(),
            pl.col("serial_number").str.strip_chars(),
            pl.col("asset_type").str.strip_chars(),
            n.depot_code("depot_code").alias("depot_code"),
            pl.col("in_service_date").str.strptime(pl.Date, "%Y-%m-%d", strict=False),
            pl.col("meter_type").str.strip_chars(),
            pl.col("meter_reading").cast(pl.Float64),
            n.status_code("status_code").alias("reported_status"),
            n.timestamp("last_updated").alias("last_updated"),
        )
        .sort("last_updated", descending=True, nulls_last=True, maintain_order=True)
        .unique(subset="asset_id", keep="first", maintain_order=True)
        .sort("asset_id")
    )
    out.write_table(df)


@incremental(semantic_version=1)
@transform.using(
    out=Output(
        paths.CLEAN_WORK_ORDER_LOG,
        checks=[
            Check(E.col("work_order_id").non_null(), "work order id present"),
            Check(E.col("opened_at").non_null(), "opened_at parsed"),
            Check(E.col("priority").is_in([1, 2, 3, 4]), "priority conformed"),
        ],
    ),
    raw=Input(paths.RAW_WORK_ORDERS),
)
def clean_work_order_log(ctx: LightweightContext, raw: LightweightInput, out: LightweightOutput) -> None:
    """Append-only, typed work-order event log.

    Incremental: each build only processes CMMS sync batches committed since the last build and
    appends them. Exact duplicate rows inside a batch are dropped here; supersession of older
    versions of the same work order happens downstream in ``work_orders_current``.
    """
    df = (
        raw.polars(lazy=True)
        .unique(maintain_order=True)
        .select(
            pl.col("work_order_id").str.strip_chars(),
            pl.col("asset_id").str.strip_chars(),
            n.depot_code("depot_code").alias("depot_code"),
            pl.col("work_order_type").str.strip_chars().str.to_lowercase(),
            pl.col("fault_code").str.strip_chars(),
            n.priority("priority").alias("priority"),
            pl.col("status").str.strip_chars().str.to_lowercase(),
            n.timestamp("opened_at").alias("opened_at"),
            n.timestamp("closed_at").alias("closed_at"),
            n.blank_to_null("awaiting_part_number").alias("awaiting_part_number"),
            n.blank_to_null("awaiting_qty").cast(pl.Int32).alias("awaiting_qty"),
            n.blank_to_null("part_used").alias("part_used"),
            n.blank_to_null("technician_id").alias("technician_id"),
            pl.col("labor_hours").cast(pl.Float64),
            n.timestamp("ingested_at").alias("ingested_at"),
        )
        .with_columns(pl.lit(ctx.is_incremental).alias("ingested_incrementally"))
    )
    out.write_table(df)


@transform.using(
    out=Output(
        paths.CLEAN_WORK_ORDERS,
        checks=[
            Check(E.primary_key("work_order_id"), "work order pk"),
            Check(
                E.col("status").is_in(["open", "in_work", "awaiting_parts", "parts_in_transit", "closed"]),
                "known status",
            ),
        ],
    ),
    log=Input(paths.CLEAN_WORK_ORDER_LOG),
)
def work_orders_current(log: LightweightInput, out: LightweightOutput) -> None:
    """Latest version of every work order (last ingested wins), with late-arrival flags."""
    df = (
        log.polars(lazy=True)
        .sort("ingested_at", maintain_order=True)
        .unique(subset="work_order_id", keep="last", maintain_order=True)
        .with_columns(
            (pl.col("status") != "closed").alias("is_open"),
            ((pl.col("ingested_at") - pl.col("opened_at")).dt.total_hours() > 72).alias("is_late_arriving"),
        )
        .sort("work_order_id")
        .drop("ingested_incrementally")
    )
    out.write_table(df)


@transform.using(
    out=Output(
        paths.CLEAN_INVENTORY,
        checks=[
            Check(E.primary_key("depot_code", "part_number"), "inventory position pk"),
            Check(E.col("qty_on_hand").gte(0), "non-negative on hand"),
            Check(E.col("depot_code").non_null(), "site resolved"),
        ],
    ),
    raw=Input(paths.RAW_INVENTORY),
)
def clean_inventory(raw: LightweightInput, out: LightweightOutput) -> None:
    df = (
        raw.polars(lazy=True)
        .select(
            n.depot_code("site").alias("depot_code"),
            pl.col("part_number").str.strip_chars(),
            pl.col("qty_on_hand").cast(pl.Int32),
            pl.col("qty_reserved").cast(pl.Int32),
            pl.col("reorder_point").cast(pl.Int32),
            n.timestamp("snapshot_ts").alias("snapshot_at"),
        )
        .sort("snapshot_at", descending=True, maintain_order=True)
        .unique(subset=["depot_code", "part_number"], keep="first", maintain_order=True)
        .sort("depot_code", "part_number")
    )
    out.write_table(df)


@transform.using(
    out=Output(
        paths.CLEAN_TELEMETRY,
        checks=[
            Check(E.primary_key("asset_id", "date"), "one row per asset-day"),
            Check(E.col("operating_hours").gte(0), "non-negative hours"),
            Check(E.col("operating_hours").lte(24), "hours within a day"),
            Check(E.col("operating_hours").non_null(), "no quarantined readings", on_error="WARN"),
        ],
    ),
    raw=Input(paths.RAW_TELEMETRY),
)
def clean_telemetry(raw: LightweightInput, out: LightweightOutput) -> None:
    """Typed daily telemetry. Physically impossible readings are quarantined (nulled + flagged), not
    dropped, so the asset-day still exists and the glitch stays visible to data owners."""
    hours = pl.col("operating_hours").cast(pl.Float64)
    valid = hours.is_between(0.0, 24.0)
    df = raw.polars(lazy=True).select(
        pl.col("asset_id").str.strip_chars(),
        pl.col("date").str.strptime(pl.Date, "%Y-%m-%d"),
        pl.when(valid).then(hours).otherwise(None).alias("operating_hours"),
        pl.col("fault_events").cast(pl.Int32),
        n.blank_to_null("max_temp_c").cast(pl.Float64).alias("max_temp_c"),
        n.blank_to_null("vibration_rms").cast(pl.Float64).alias("vibration_rms"),
        pl.when(valid).then(None).otherwise(pl.lit("hours_out_of_range")).alias("quality_flag"),
    )
    out.write_table(df)
