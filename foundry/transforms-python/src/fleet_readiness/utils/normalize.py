"""Conformance rules for codes that the source systems disagree on."""

from __future__ import annotations

import polars as pl

DEPOT_ALIASES: dict[str, str] = {
    "tac": "TAC",
    "tacoma depot": "TAC",
    "jblm-tac": "TAC",
    "sat": "SAT",
    "san antonio": "SAT",
    "sa-log": "SAT",
    "cbg": "CBG",
    "columbus ga": "CBG",
    "cbg-01": "CBG",
    "fay": "FAY",
    "fayetteville": "FAY",
    "cos": "COS",
    "colo springs": "COS",
    "cos-dep": "COS",
    "kil": "KIL",
    "killeen": "KIL",
    "kil-hmd": "KIL",
}
VALID_DEPOTS = sorted(set(DEPOT_ALIASES.values()))

STATUS_ALIASES: dict[str, str] = {
    "fmc": "FMC",
    "fully mission capable": "FMC",
    "pmc": "PMC",
    "partially mission capable": "PMC",
    "nmcm": "NMCM",
    "nmc-m": "NMCM",
    "nmc (maint)": "NMCM",
    "nmcs": "NMCS",
    "nmc-s": "NMCS",
    "nmc (supply)": "NMCS",
}
VALID_STATUSES = ["FMC", "PMC", "NMCM", "NMCS"]

PRIORITY_ALIASES: dict[str, int] = {
    "1": 1,
    "p1": 1,
    "critical": 1,
    "urgent": 1,
    "2": 2,
    "p2": 2,
    "high": 2,
    "3": 3,
    "p3": 3,
    "routine": 3,
    "medium": 3,
    "4": 4,
    "p4": 4,
    "low": 4,
    "deferred": 4,
}

TIMESTAMP_FORMATS = ["%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"]

ASSET_TYPE_NAMES = {
    "RW-60": "Utility rotary-wing aircraft",
    "MTV-5T": "Medium tactical vehicle (5-ton)",
    "LTV-4": "Light tactical vehicle",
    "GEN-60K": "60 kW tactical generator",
    "MHE-10K": "10K rough-terrain forklift",
}
ASSET_TYPE_SKILL = {"RW-60": "rotary", "MTV-5T": "ground", "LTV-4": "ground", "GEN-60K": "power", "MHE-10K": "ground"}
PM_INTERVAL_DAYS = {"RW-60": 60, "MTV-5T": 90, "LTV-4": 90, "GEN-60K": 120, "MHE-10K": 90}


def _key(col: str) -> pl.Expr:
    return pl.col(col).str.strip_chars().str.to_lowercase()


def depot_code(col: str) -> pl.Expr:
    """Map free-text site names onto canonical depot codes; unknown values become null."""
    return _key(col).replace_strict(DEPOT_ALIASES, default=None, return_dtype=pl.String)


def status_code(col: str) -> pl.Expr:
    return _key(col).replace_strict(STATUS_ALIASES, default=None, return_dtype=pl.String)


def priority(col: str) -> pl.Expr:
    return _key(col).replace_strict(PRIORITY_ALIASES, default=None, return_dtype=pl.Int32)


def timestamp(col: str) -> pl.Expr:
    """Parse a column that mixes several timestamp formats (sources disagree, so try each)."""
    s = pl.col(col).str.strip_chars()
    return pl.coalesce([s.str.strptime(pl.Datetime("us"), fmt, strict=False) for fmt in TIMESTAMP_FORMATS])


def blank_to_null(col: str) -> pl.Expr:
    s = pl.col(col).str.strip_chars()
    return pl.when(s == "").then(None).otherwise(s)
