"""Readiness status derivation and the explainable readiness score.

The same rules are implemented three times on purpose, because that is how they are consumed
in Foundry: vectorised in this pipeline (Polars), as a TypeScript Function for on-demand what-if
scoring, and in the local Ontology emulator's action handlers. ``foundry/ontology/test-vectors``
holds shared cases; every implementation is tested against them.

Status (Army-style maintenance readiness codes):
    NMCS  - not mission capable, supply: any open work order awaiting parts (or parts in transit)
    NMCM  - not mission capable, maintenance: open corrective priority 1, or priority 2 in work
    PMC   - partially mission capable: any other open corrective work order
    FMC   - fully mission capable (open preventive work orders do not ground an asset)

Score (0-100) = status base - reliability penalty - fault-trend penalty - PM-overdue penalty
    status base         FMC 100, PMC 75, NMCM 35, NMCS 25
    reliability penalty 20 * clamp(1 - mtbf_ratio, 0, 0.5)          (0-10; mtbf_ratio = asset MTBF / type median)
    fault trend penalty 10 * clamp(fault_trend_ratio - 1, 0, 1)     (0-10; 30-day fault rate / 150-day baseline)
    PM overdue penalty  min(10, pm_overdue_days / 3)                (0-10)
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

STATUS_BASE = {"FMC": 100.0, "PMC": 75.0, "NMCM": 35.0, "NMCS": 25.0}
SUPPLY_HOLD_STATUSES = ("awaiting_parts", "parts_in_transit")
OPEN_STATUSES = ("open", "in_work", "awaiting_parts", "parts_in_transit")


@dataclass(frozen=True)
class ScoreBreakdown:
    score: float
    status_base: float
    reliability_penalty: float
    fault_trend_penalty: float
    pm_overdue_penalty: float


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def readiness_score(
    status: str, mtbf_ratio: float | None, fault_trend_ratio: float | None, pm_overdue_days: float | None
) -> ScoreBreakdown:
    base = STATUS_BASE[status]
    rel = 20.0 * _clamp(1.0 - (mtbf_ratio if mtbf_ratio is not None else 1.0), 0.0, 0.5)
    trend = 10.0 * _clamp((fault_trend_ratio if fault_trend_ratio is not None else 1.0) - 1.0, 0.0, 1.0)
    pm = min(10.0, max(0.0, pm_overdue_days or 0.0) / 3.0)
    score = round(_clamp(base - rel - trend - pm, 0.0, 100.0), 1)
    return ScoreBreakdown(score, base, round(rel, 2), round(trend, 2), round(pm, 2))


def readiness_score_exprs() -> list[pl.Expr]:
    """Vectorised equivalent of :func:`readiness_score` (expects the four input columns)."""
    base = pl.col("readiness_status").replace_strict(STATUS_BASE, return_dtype=pl.Float64)
    rel = 20.0 * (1.0 - pl.col("mtbf_ratio").fill_null(1.0)).clip(0.0, 0.5)
    trend = 10.0 * (pl.col("fault_trend_ratio").fill_null(1.0) - 1.0).clip(0.0, 1.0)
    pm = (pl.col("pm_overdue_days").fill_null(0.0).clip(lower_bound=0.0) / 3.0).clip(upper_bound=10.0)
    return [
        base.alias("score_status_base"),
        rel.round(2).alias("score_reliability_penalty"),
        trend.round(2).alias("score_fault_trend_penalty"),
        pm.round(2).alias("score_pm_overdue_penalty"),
        (base - rel - trend - pm).clip(0.0, 100.0).round(1).alias("readiness_score"),
    ]


def derive_status_expr() -> pl.Expr:
    """Per-asset status from aggregated open work-order flags (see module docstring)."""
    return (
        pl.when(pl.col("open_awaiting_parts") > 0)
        .then(pl.lit("NMCS"))
        .when(pl.col("open_grounding_maint") > 0)
        .then(pl.lit("NMCM"))
        .when(pl.col("open_corrective") > 0)
        .then(pl.lit("PMC"))
        .otherwise(pl.lit("FMC"))
    )


def derive_status(open_work_orders: list[dict[str, object]]) -> str:
    """Scalar version used by the Ontology emulator after an Action edits work orders."""
    corrective = [w for w in open_work_orders if w.get("work_order_type") == "corrective"]
    if any(w.get("status") in SUPPLY_HOLD_STATUSES for w in open_work_orders):
        return "NMCS"
    if any(w.get("priority") == 1 or (w.get("priority") == 2 and w.get("status") == "in_work") for w in corrective):
        return "NMCM"
    if corrective:
        return "PMC"
    return "FMC"
