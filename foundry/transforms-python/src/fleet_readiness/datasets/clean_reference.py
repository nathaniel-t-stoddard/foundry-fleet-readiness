"""Reference data: depots, parts catalog, technicians, missions."""

from __future__ import annotations

import polars as pl

from fleet_readiness import paths
from fleet_readiness.utils import normalize as n
from transforms import expectations as E
from transforms.api import Check, Input, LightweightInput, LightweightOutput, Output, transform


@transform.using(
    out=Output(paths.CLEAN_DEPOTS, checks=[Check(E.primary_key("depot_code"), "depot pk")]),
    raw=Input(paths.RAW_DEPOTS),
)
def clean_depots(raw: LightweightInput, out: LightweightOutput) -> None:
    df = raw.polars(lazy=True).select(
        pl.col("depot_code").str.strip_chars().str.to_uppercase(),
        pl.col("depot_name").str.strip_chars(),
        pl.col("latitude").cast(pl.Float64),
        pl.col("longitude").cast(pl.Float64),
        pl.col("region").str.strip_chars(),
    )
    out.write_table(df)


@transform.using(
    out=Output(
        paths.CLEAN_PARTS,
        checks=[
            Check(E.primary_key("part_number"), "part pk"),
            Check(E.col("part_number").matches(r"^\d{4}-\d{2}-\d{3}-\d{4}$"), "NSN format"),
            Check(E.col("unit_cost_usd").gt(0), "positive unit cost", on_error="WARN"),
        ],
    ),
    raw=Input(paths.RAW_PARTS),
)
def clean_parts(raw: LightweightInput, out: LightweightOutput) -> None:
    df = (
        raw.polars(lazy=True)
        .select(
            pl.col("part_number").str.strip_chars(),
            pl.col("nomenclature").str.strip_chars(),
            pl.col("compatible_types").str.strip_chars().alias("compatible_asset_type"),
            pl.col("unit_cost_usd").cast(pl.Float64),
            pl.col("lead_time_days").cast(pl.Int32),
            pl.col("criticality").str.strip_chars().str.to_uppercase(),
        )
        .unique(subset="part_number", keep="first", maintain_order=True)
    )
    out.write_table(df)


@transform.using(
    out=Output(
        paths.CLEAN_TECHNICIANS,
        checks=[
            Check(E.primary_key("technician_id"), "technician pk"),
            Check(E.col("depot_code").non_null(), "depot resolved"),
        ],
    ),
    raw=Input(paths.RAW_TECHNICIANS),
)
def clean_technicians(raw: LightweightInput, out: LightweightOutput) -> None:
    df = raw.polars(lazy=True).select(
        pl.col("technician_id").str.strip_chars(),
        pl.col("full_name").str.strip_chars(),
        n.depot_code("home_depot").alias("depot_code"),
        pl.col("skill").str.strip_chars().str.to_lowercase(),
        pl.col("certification_level").cast(pl.Int32),
    )
    out.write_table(df)


@transform.using(
    out=Output(
        paths.CLEAN_MISSIONS,
        checks=[
            Check(E.primary_key("mission_id"), "mission pk"),
            Check(E.col("depot_code").non_null(), "depot resolved"),
            Check(E.col("qty_required").gt(0), "positive quantity"),
        ],
    ),
    raw=Input(paths.RAW_MISSIONS),
)
def clean_missions(raw: LightweightInput, out: LightweightOutput) -> None:
    df = raw.polars(lazy=True).select(
        pl.col("mission_id").str.strip_chars(),
        pl.col("mission_name").str.strip_chars(),
        n.depot_code("depot_code").alias("depot_code"),
        pl.col("asset_type_required").str.strip_chars(),
        pl.col("qty_required").cast(pl.Int32),
        n.timestamp("start_at").alias("start_at"),
        n.timestamp("end_at").alias("end_at"),
        pl.col("priority").cast(pl.Int32),
    )
    out.write_table(df)
