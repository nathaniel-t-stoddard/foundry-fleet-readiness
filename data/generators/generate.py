"""Deterministic synthetic source-system extracts for the fleet readiness scenario.

Simulates what an FDE receives on day one from four systems that were never designed to agree:

* CMMS (maintenance management): assets, work orders (two sync batches, the second containing
  late-arriving records and status updates), technicians
* ERP / supply: parts catalog and inventory positions
* Telemetry platform: daily per-asset usage and fault summaries
* Operations: upcoming mission schedule

The data is intentionally dirty (duplicate rows, inconsistent depot/status/priority codes, mixed
timestamp formats, stale reported status) and ships with ``ground_truth.json`` so the cleaning
pipeline can be validated. Everything is synthetic; no real units, people or equipment.

Usage: python data/generators/generate.py --out data/raw --assets 400 --seed 7
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

AS_OF = datetime(2026, 12, 15, 6, 0, 0)

DEPOTS = [
    (
        "TAC",
        "Tacoma Maintenance Depot",
        47.2529,
        -122.4443,
        "Pacific Northwest",
        ["tac", "TAC ", "Tacoma Depot", "JBLM-TAC"],
    ),
    ("SAT", "San Antonio Logistics Center", 29.4241, -98.4936, "South Central", ["sat", "San Antonio", "SA-LOG"]),
    ("CBG", "Columbus Sustainment Depot", 32.4610, -84.9877, "Southeast", ["cbg", "Columbus GA", "CBG-01"]),
    ("FAY", "Fayetteville Readiness Depot", 35.0527, -78.8784, "Mid-Atlantic", ["fay", "Fayetteville", "FAY "]),
    ("COS", "Colorado Springs Depot", 38.8339, -104.8214, "Mountain", ["cos", "Colo Springs", "COS-DEP"]),
    ("KIL", "Killeen Heavy Maintenance Depot", 31.1171, -97.7278, "South Central", ["kil", "Killeen", "KIL-HMD"]),
]
DEPOT_WEIGHTS = [0.17, 0.15, 0.16, 0.19, 0.13, 0.20]


@dataclass
class AssetType:
    code: str
    name: str
    share: float
    meter: str
    fail_every_days: float
    pm_interval_days: int
    part_prob: float
    skill: str
    parts: list[str] = field(default_factory=list)


ASSET_TYPES = [
    AssetType("RW-60", "Utility rotary-wing aircraft", 0.18, "flight_hours", 42, 60, 0.70, "rotary"),
    AssetType("MTV-5T", "Medium tactical vehicle (5-ton)", 0.30, "miles", 70, 90, 0.60, "ground"),
    AssetType("LTV-4", "Light tactical vehicle", 0.25, "miles", 80, 90, 0.55, "ground"),
    AssetType("GEN-60K", "60 kW tactical generator", 0.17, "engine_hours", 100, 120, 0.50, "power"),
    AssetType("MHE-10K", "10K rough-terrain forklift", 0.10, "engine_hours", 90, 90, 0.50, "ground"),
]

PART_NAMES = {
    "RW-60": [
        "Main rotor damper",
        "Tail rotor gearbox",
        "Fuel control unit",
        "Starter generator",
        "Hydraulic pump",
        "Swashplate bearing",
        "Engine igniter",
        "Pitot-static probe",
        "Tail rotor pitch link",
        "Oil cooler fan",
        "Flight control servo",
        "Transmission chip detector",
        "Landing gear strut seal",
        "Avionics power supply",
        "Cockpit display unit",
    ],
    "MTV-5T": [
        "Alternator 200A",
        "Injector set",
        "Transmission seal kit",
        "Brake chamber",
        "Air compressor",
        "Turbocharger",
        "Radiator core",
        "Steering gear",
        "Wheel hub assembly",
        "CTIS valve",
        "Fuel lift pump",
        "Starter motor",
        "Driveshaft U-joint",
        "ECU module",
        "Cab door actuator",
    ],
    "LTV-4": [
        "Half-shaft assembly",
        "Glow plug set",
        "Brake caliper",
        "Serpentine belt kit",
        "Power steering pump",
        "Water pump",
        "Transfer case seal",
        "Shock absorber",
        "Fuel injection pump",
        "Battery 6TL",
        "Alternator 400A",
        "Ball joint",
        "Radiator hose kit",
        "Wiper motor",
        "Gunner hatch hinge",
    ],
    "GEN-60K": [
        "Voltage regulator",
        "Fuel injector",
        "Exciter rotor",
        "Coolant pump",
        "Control panel PCB",
        "Air filter element",
        "Starter solenoid",
        "Load bank contactor",
        "Governor actuator",
        "Exhaust gasket set",
        "Oil pressure sender",
        "Frequency transducer",
    ],
    "MHE-10K": [
        "Hydraulic lift cylinder",
        "Mast chain",
        "Steer axle bearing",
        "Transmission control valve",
        "Drive motor brush set",
        "Tilt cylinder seal",
        "Parking brake cable",
        "Radiator",
        "Fork carriage roller",
        "Torque converter",
    ],
}

FAULT_CODES = {
    "RW-60": ["ENG-OVERTEMP", "HYD-PRESS-LOW", "TR-VIBRATION", "XMSN-CHIP", "AVIONICS-FAIL", "FUEL-FLOW"],
    "MTV-5T": ["ENG-NO-START", "AIR-LEAK", "BRAKE-FAULT", "XMSN-SLIP", "ELEC-CHARGING", "COOLANT-LEAK"],
    "LTV-4": ["ENG-NO-START", "STEERING-FAULT", "BRAKE-FAULT", "SUSPENSION", "ELEC-CHARGING", "DRIVETRAIN"],
    "GEN-60K": ["NO-OUTPUT", "OVERFREQ", "LOW-OIL-PRESS", "FUEL-STARVE", "CONTROL-FAULT"],
    "MHE-10K": ["HYD-LEAK", "MAST-BIND", "DRIVE-FAULT", "BRAKE-FAULT", "OVERHEAT"],
}

STATUS_VARIANTS = {
    "FMC": ["FMC", "fmc", "Fully Mission Capable", "FMC "],
    "PMC": ["PMC", "pmc", "Partially Mission Capable"],
    "NMCM": ["NMCM", "NMC-M", "nmcm", "NMC (Maint)"],
    "NMCS": ["NMCS", "NMC-S", "nmcs", "NMC (Supply)"],
}
PRIORITY_VARIANTS = {
    1: ["1", "P1", "CRITICAL", "urgent"],
    2: ["2", "P2", "HIGH", "high"],
    3: ["3", "P3", "ROUTINE", "Medium"],
    4: ["4", "P4", "LOW", "deferred"],
}
TS_FORMATS = ["%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M", "%Y-%m-%dT%H:%M:%SZ"]
FIRST = [
    "Avery",
    "Jordan",
    "Riley",
    "Casey",
    "Morgan",
    "Quinn",
    "Reese",
    "Skyler",
    "Rowan",
    "Emerson",
    "Hayden",
    "Parker",
    "Sawyer",
    "Finley",
    "Dakota",
    "Jamie",
    "Kendall",
    "Logan",
    "Peyton",
    "Taylor",
]
LAST = [
    "Alvarez",
    "Brooks",
    "Chen",
    "Diaz",
    "Ellis",
    "Foster",
    "Grant",
    "Hughes",
    "Ibarra",
    "Jensen",
    "Khan",
    "Lopez",
    "Murphy",
    "Nguyen",
    "Ortiz",
    "Patel",
    "Reyes",
    "Silva",
    "Turner",
    "Walker",
    "Young",
    "Zimmer",
]


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


class Generator:
    def __init__(self, n_assets: int, days: int, seed: int) -> None:
        self.rng = random.Random(seed)
        self.n_assets = n_assets
        self.days = days
        self.truth: dict[str, object] = {"as_of": AS_OF.isoformat(), "seed": seed}

    # -- helpers ---------------------------------------------------------------------------------
    def ts(self, dt: datetime) -> str:
        return dt.strftime(self.rng.choice(TS_FORMATS))

    def depot_variant(self, code: str) -> str:
        if self.rng.random() < 0.75:
            return code
        variants = next(d[5] for d in DEPOTS if d[0] == code)
        return self.rng.choice(variants)

    def nsn(self) -> str:
        r = self.rng
        return f"{r.randint(1005, 6150):04d}-01-{r.randint(100, 999):03d}-{r.randint(1000, 9999):04d}"

    # -- generation ------------------------------------------------------------------------------
    def depots(self) -> list[dict[str, object]]:
        return [
            {"depot_code": c, "depot_name": n, "latitude": lat, "longitude": lon, "region": reg}
            for c, n, lat, lon, reg, _ in DEPOTS
        ]

    def parts(self) -> list[dict[str, object]]:
        rows = []
        for at in ASSET_TYPES:
            for name in PART_NAMES[at.code]:
                pn = self.nsn()
                at.parts.append(pn)
                rows.append(
                    {
                        "part_number": pn,
                        "nomenclature": name,
                        "compatible_types": at.code,
                        "unit_cost_usd": round(self.rng.lognormvariate(7.2 if at.code == "RW-60" else 6.2, 0.9), 2),
                        "lead_time_days": self.rng.choice([7, 14, 21, 30, 45, 60, 90]),
                        "criticality": self.rng.choices(["A", "B", "C"], [0.3, 0.45, 0.25])[0],
                    }
                )
        return rows

    def assets(self) -> list[dict[str, object]]:
        rows = []
        counts: dict[str, int] = {}
        types = self.rng.choices(ASSET_TYPES, [t.share for t in ASSET_TYPES], k=self.n_assets)
        for at in types:
            counts[at.code] = counts.get(at.code, 0) + 1
            depot = self.rng.choices([d[0] for d in DEPOTS], DEPOT_WEIGHTS)[0]
            in_service = AS_OF - timedelta(days=self.rng.randint(365, 365 * 18))
            rows.append(
                {
                    "asset_id": f"{at.code}-{counts[at.code]:04d}",
                    "serial_number": f"SN{self.rng.randint(10_000_000, 99_999_999)}",
                    "asset_type": at.code,
                    "depot_code": depot,
                    "in_service_date": in_service.date().isoformat(),
                    "meter_type": at.meter,
                    "_reliability": self.rng.lognormvariate(0, 0.45),  # >1 = fails more often
                }
            )
        return rows

    def technicians(self) -> list[dict[str, object]]:
        rows, i = [], 0
        for code, *_ in DEPOTS:
            for skill, n in (("rotary", 5), ("ground", 8), ("power", 3)):
                for _ in range(n):
                    i += 1
                    rows.append(
                        {
                            "technician_id": f"T{i:04d}",
                            "full_name": f"{self.rng.choice(FIRST)} {self.rng.choice(LAST)}",
                            "home_depot": self.depot_variant(code),
                            "skill": skill,
                            "certification_level": self.rng.choices([1, 2, 3], [0.4, 0.4, 0.2])[0],
                        }
                    )
        return rows

    def run(self, out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        depots = self.depots()
        parts = self.parts()
        assets = self.assets()
        techs = self.technicians()
        types = {t.code: t for t in ASSET_TYPES}
        techs_by_skill_depot: dict[tuple[str, str], list[str]] = {}
        for t in techs:
            home = next(d[0] for d in DEPOTS if t["home_depot"] in (d[0], *d[5]))
            techs_by_skill_depot.setdefault((str(t["skill"]), home), []).append(str(t["technician_id"]))

        # ---- historical (closed) work orders --------------------------------------------------
        wos: list[dict[str, object]] = []
        wo_seq = 0
        start = AS_OF - timedelta(days=self.days)
        for a in assets:
            at = types[str(a["asset_type"])]
            rate = float(a["_reliability"]) / at.fail_every_days
            day = 0.0
            while True:
                day += self.rng.expovariate(rate)
                opened = start + timedelta(days=day, hours=self.rng.randint(0, 23))
                if opened > AS_OF - timedelta(days=45):
                    break
                needs_part = self.rng.random() < at.part_prob
                repair_days = self.rng.uniform(4, 35) if needs_part else self.rng.uniform(0.3, 4)
                wo_seq += 1
                wos.append(
                    self._wo(
                        wo_seq,
                        a,
                        at,
                        opened,
                        opened + timedelta(days=repair_days),
                        "corrective",
                        needs_part,
                        techs_by_skill_depot,
                    )
                )
            pm = start + timedelta(days=self.rng.randint(0, at.pm_interval_days))
            while pm < AS_OF - timedelta(days=10):
                wo_seq += 1
                wos.append(
                    self._wo(
                        wo_seq,
                        a,
                        at,
                        pm,
                        pm + timedelta(days=self.rng.uniform(0.5, 2)),
                        "preventive",
                        False,
                        techs_by_skill_depot,
                    )
                )
                pm += timedelta(days=at.pm_interval_days + self.rng.randint(-7, 14))

        # ---- current state: open work orders drive true readiness status ---------------------
        status_truth: dict[str, str] = {}
        demand: list[dict[str, object]] = []
        shuffled = assets[:]
        self.rng.shuffle(shuffled)
        n = len(assets)
        bands = {"NMCS": int(n * 0.12), "NMCM": int(n * 0.07), "PMC": int(n * 0.08)}
        idx = 0
        for status, count in bands.items():
            for a in shuffled[idx : idx + count]:
                at = types[str(a["asset_type"])]
                status_truth[str(a["asset_id"])] = status
                if status == "NMCS":
                    for _ in range(self.rng.choices([1, 2], [0.75, 0.25])[0]):
                        opened = AS_OF - timedelta(days=self.rng.uniform(2, 40))
                        wo_seq += 1
                        wo = self._wo(
                            wo_seq,
                            a,
                            at,
                            opened,
                            None,
                            "corrective",
                            True,
                            techs_by_skill_depot,
                            status="awaiting_parts",
                            priority=self.rng.choice([1, 1, 2]),
                        )
                        wos.append(wo)
                        demand.append(
                            {
                                "asset_id": a["asset_id"],
                                "depot": a["depot_code"],
                                "part_number": wo["awaiting_part_number"],
                                "qty": int(str(wo["awaiting_qty"])),
                            }
                        )
                elif status == "NMCM":
                    opened = AS_OF - timedelta(days=self.rng.uniform(0.5, 12))
                    wo_seq += 1
                    wos.append(
                        self._wo(
                            wo_seq,
                            a,
                            at,
                            opened,
                            None,
                            "corrective",
                            False,
                            techs_by_skill_depot,
                            status="in_work",
                            priority=1,
                        )
                    )
                else:  # PMC: degraded but usable, deferred defect
                    opened = AS_OF - timedelta(days=self.rng.uniform(1, 30))
                    wo_seq += 1
                    wos.append(
                        self._wo(
                            wo_seq,
                            a,
                            at,
                            opened,
                            None,
                            "corrective",
                            False,
                            techs_by_skill_depot,
                            status="open",
                            priority=self.rng.choice([3, 4]),
                        )
                    )
            idx += count
        for a in shuffled[idx:]:
            status_truth[str(a["asset_id"])] = "FMC"
            if self.rng.random() < 0.12:  # scheduled PM that has not grounded the asset
                at = types[str(a["asset_type"])]
                wo_seq += 1
                wos.append(
                    self._wo(
                        wo_seq,
                        a,
                        at,
                        AS_OF - timedelta(days=self.rng.uniform(0, 3)),
                        None,
                        "preventive",
                        False,
                        techs_by_skill_depot,
                        status="open",
                        priority=4,
                    )
                )

        # ---- inventory: awaited parts are short locally; some spare stock sits elsewhere -----
        inventory = self._inventory(assets, demand, types)

        # ---- sync batches: batch 2 = late arrivals + status updates -------------------------
        batch1, batch2 = [], []
        cutoff = AS_OF - timedelta(days=3)
        updates = 0
        for wo in wos:
            ingested = datetime.fromisoformat(str(wo["_ingested_at"]))
            if ingested >= cutoff:
                batch2.append(wo)
            elif wo["status"] in ("awaiting_parts", "in_work") and self.rng.random() < 0.3:
                earlier = dict(wo, status="open", _ingested_at=(ingested - timedelta(hours=6)).isoformat())
                batch1.append(earlier)
                batch2.append(dict(wo, _ingested_at=(cutoff + timedelta(hours=self.rng.randint(1, 60))).isoformat()))
                updates += 1
            else:
                batch1.append(wo)
        late = sum(1 for wo in batch2 if datetime.fromisoformat(str(wo["opened_at_dt"])) < cutoff - timedelta(days=3))
        batch1_rows = [self._wo_row(w) for w in batch1]
        dup1 = self.rng.sample(batch1_rows, k=int(len(batch1_rows) * 0.02))  # re-sent rows from a retried sync
        batch1_rows.extend(dup1)
        self.rng.shuffle(batch1_rows)

        # ---- assets extract: stale reported status and duplicate rows -----------------------
        asset_rows, drift = [], 0
        for a in assets:
            truth = status_truth[str(a["asset_id"])]
            reported = truth
            if self.rng.random() < 0.05:
                reported = self.rng.choice([s for s in STATUS_VARIANTS if s != truth])
                drift += 1
            row = {k: v for k, v in a.items() if not k.startswith("_")}
            row["depot_code"] = self.depot_variant(str(a["depot_code"]))
            row["status_code"] = self.rng.choice(STATUS_VARIANTS[reported])
            row["meter_reading"] = round(self.rng.uniform(200, 9000), 1)
            row["last_updated"] = self.ts(AS_OF - timedelta(hours=self.rng.randint(1, 72)))
            asset_rows.append(row)
        dup_assets = []
        for row in self.rng.sample(asset_rows, k=int(len(asset_rows) * 0.03)):
            older = dict(row)
            older["status_code"] = self.rng.choice(STATUS_VARIANTS[self.rng.choice(list(STATUS_VARIANTS))])
            older["last_updated"] = self.ts(AS_OF - timedelta(days=self.rng.randint(20, 90)))
            dup_assets.append(older)
        asset_rows.extend(dup_assets)
        self.rng.shuffle(asset_rows)

        telemetry = self._telemetry(assets, status_truth, types)
        missions = self._missions()

        self._write(out / "depots.csv", depots)
        self._write(out / "parts_catalog.csv", parts)
        self._write(out / "assets.csv", asset_rows)
        self._write(out / "technicians.csv", techs)
        self._write(out / "inventory.csv", inventory)
        self._write(out / "work_orders_batch1.csv", batch1_rows)
        self._write(out / "work_orders_batch2.csv", [self._wo_row(w) for w in batch2])
        self._write(out / "telemetry_daily.csv", telemetry)
        self._write(out / "missions.csv", missions)

        status_counts: dict[str, int] = {}
        for s in status_truth.values():
            status_counts[s] = status_counts.get(s, 0) + 1
        self.truth.update(
            {
                "assets_unique": len(assets),
                "asset_duplicate_rows": len(dup_assets),
                "reported_status_drift": drift,
                "work_orders_unique": len(wos),
                "work_order_exact_duplicates_batch1": len(dup1),
                "work_order_status_updates_in_batch2": updates,
                "late_arriving_work_orders_batch2": late,
                "status_counts": status_counts,
                "parts_demand_rows": len(demand),
                "status_by_asset": status_truth,
            }
        )
        (out / "ground_truth.json").write_text(json.dumps(self.truth, indent=2))
        print(json.dumps({k: v for k, v in self.truth.items() if k != "status_by_asset"}, indent=2))

    def _wo(
        self,
        seq: int,
        a: dict[str, object],
        at: AssetType,
        opened: datetime,
        closed: datetime | None,
        wo_type: str,
        needs_part: bool,
        techs: dict[tuple[str, str], list[str]],
        status: str | None = None,
        priority: int | None = None,
    ) -> dict[str, object]:
        part = self.rng.choice(at.parts) if needs_part else ""
        if priority is None:
            priority = 4 if wo_type == "preventive" else self.rng.choices([1, 2, 3], [0.35, 0.45, 0.2])[0]
        if status is None:
            status = "closed" if closed and closed <= AS_OF else "in_work"
        labor = round(self.rng.uniform(1, 30) if wo_type == "corrective" else self.rng.uniform(1, 8), 1)
        last_event = closed if closed else opened
        ingest_lag = timedelta(hours=self.rng.randint(1, 30))
        if self.rng.random() < 0.04:  # late-arriving record from a disconnected site
            ingest_lag = timedelta(days=self.rng.uniform(4, 25))
        ingested = min(last_event + ingest_lag, AS_OF)
        pool = techs.get((at.skill, str(a["depot_code"]))) or [""]
        return {
            "work_order_id": f"WO-{seq:07d}",
            "asset_id": a["asset_id"],
            "depot_code": a["depot_code"],
            "work_order_type": wo_type,
            "fault_code": self.rng.choice(FAULT_CODES[at.code]) if wo_type == "corrective" else "PM-SCHEDULED",
            "priority": priority,
            "status": status,
            "opened_at_dt": opened.isoformat(),
            "closed_at_dt": closed.isoformat() if closed and closed <= AS_OF else "",
            "awaiting_part_number": part if status == "awaiting_parts" else "",
            "awaiting_qty": self.rng.choice([1, 1, 1, 2]) if status == "awaiting_parts" else "",
            "part_used": part if status == "closed" else "",
            "technician_id": self.rng.choice(pool),
            "labor_hours": labor,
            "_ingested_at": ingested.isoformat(),
        }

    def _wo_row(self, wo: dict[str, object]) -> dict[str, object]:
        opened = datetime.fromisoformat(str(wo["opened_at_dt"]))
        closed = str(wo["closed_at_dt"])
        return {
            "work_order_id": wo["work_order_id"],
            "asset_id": wo["asset_id"],
            "depot_code": self.depot_variant(str(wo["depot_code"])),
            "work_order_type": wo["work_order_type"],
            "fault_code": wo["fault_code"],
            "priority": self.rng.choice(PRIORITY_VARIANTS[int(str(wo["priority"]))]),
            "status": wo["status"],
            "opened_at": self.ts(opened),
            "closed_at": self.ts(datetime.fromisoformat(closed)) if closed else "",
            "awaiting_part_number": wo["awaiting_part_number"],
            "awaiting_qty": wo["awaiting_qty"],
            "part_used": wo["part_used"],
            "technician_id": wo["technician_id"],
            "labor_hours": wo["labor_hours"],
            "ingested_at": datetime.fromisoformat(str(wo["_ingested_at"])).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def _inventory(
        self, assets: list[dict[str, object]], demand: list[dict[str, object]], types: dict[str, AssetType]
    ) -> list[dict[str, object]]:
        depot_codes = [d[0] for d in DEPOTS]
        types_at_depot = {c: {str(a["asset_type"]) for a in assets if a["depot_code"] == c} for c in depot_codes}
        stock: dict[tuple[str, str], list[int]] = {}
        for c in depot_codes:
            for tcode in sorted(types_at_depot[c]):  # sorted: set order changes per process
                for pn in types[tcode].parts:
                    on_hand = self.rng.choices([0, 1, 2, 3, 5], [0.45, 0.25, 0.15, 0.1, 0.05])[0]
                    stock[(c, pn)] = [on_hand, 0]
        need: dict[tuple[str, str], int] = {}
        for d in demand:
            key = (str(d["depot"]), str(d["part_number"]))
            need[key] = need.get(key, 0) + int(str(d["qty"]))
        for depot, pn in need:
            stock[(depot, pn)] = [0, 0]  # the reason these assets are NMCS: nothing on the shelf
            # elsewhere in the network: maybe spare stock, some of it already reserved
            others = [c for c in depot_codes if c != depot]
            for c in self.rng.sample(others, k=self.rng.choice([0, 1, 1, 2])):
                on_hand, reserved = stock.get((c, pn), [0, 0])
                stock[(c, pn)] = [on_hand + self.rng.choice([1, 1, 2]), reserved + self.rng.choice([0, 0, 1])]
        rows = []
        snap = AS_OF - timedelta(hours=2)
        for (c, pn), (on_hand, reserved) in sorted(stock.items()):
            rows.append(
                {
                    "site": self.depot_variant(c),
                    "part_number": pn,
                    "qty_on_hand": on_hand,
                    "qty_reserved": min(reserved, on_hand),
                    "reorder_point": self.rng.choice([1, 2, 3]),
                    "snapshot_ts": self.ts(snap),
                }
            )
        return rows

    def _telemetry(
        self, assets: list[dict[str, object]], status: dict[str, str], types: dict[str, AssetType]
    ) -> list[dict[str, object]]:
        rows = []
        glitches = 0
        for a in assets:
            rel = float(a["_reliability"])
            st = status[str(a["asset_id"])]
            down_days = {"NMCS": self.rng.randint(3, 40), "NMCM": self.rng.randint(1, 12)}.get(st, 0)
            util = {"RW-60": 2.5, "MTV-5T": 4.0, "LTV-4": 4.5, "GEN-60K": 9.0, "MHE-10K": 5.0}[str(a["asset_type"])]
            for d in range(180, 0, -1):
                day = (AS_OF - timedelta(days=d)).date()
                grounded = d <= down_days
                hours = 0.0 if grounded else min(23.5, max(0.0, self.rng.gauss(util, util * 0.4)))
                if self.rng.random() < 0.0005:  # sensor/transmission glitch the pipeline must quarantine
                    hours = self.rng.choice([26.5, 31.0, 48.0, -2.0])
                    glitches += 1
                trend = 1 + (180 - d) / 180 * (rel - 1) * 0.8
                faults = 0 if grounded else self._poisson(0.04 * rel * trend * (1 + hours / 10))
                rows.append(
                    {
                        "asset_id": a["asset_id"],
                        "date": day.isoformat(),
                        "operating_hours": round(hours, 2),
                        "fault_events": faults,
                        "max_temp_c": round(self.rng.gauss(88 + 6 * (rel - 1), 4), 1) if hours else "",
                        "vibration_rms": round(abs(self.rng.gauss(0.9 * rel * trend, 0.12)), 3) if hours else "",
                    }
                )
        self.truth["telemetry_glitch_rows"] = glitches
        return rows

    def _missions(self) -> list[dict[str, object]]:
        rows = []
        for i in range(1, 81):
            start = AS_OF + timedelta(days=self.rng.uniform(1, 30), hours=self.rng.randint(0, 23))
            at = self.rng.choices(ASSET_TYPES, [t.share for t in ASSET_TYPES])[0]
            rows.append(
                {
                    "mission_id": f"MSN-{i:04d}",
                    "mission_name": f"{self.rng.choice(['Iron', 'Swift', 'Granite', 'Harbor', 'Summit', 'Falcon'])} "
                    f"{self.rng.choice(['Relay', 'Lift', 'Shield', 'Bridge', 'Anchor', 'Beacon'])} {i}",
                    "depot_code": self.depot_variant(self.rng.choices([d[0] for d in DEPOTS], DEPOT_WEIGHTS)[0]),
                    "asset_type_required": at.code,
                    "qty_required": self.rng.randint(3, 10),
                    "start_at": self.ts(start),
                    "end_at": self.ts(start + timedelta(days=self.rng.uniform(1, 10))),
                    "priority": self.rng.choices([1, 2, 3], [0.25, 0.5, 0.25])[0],
                }
            )
        return rows

    def _poisson(self, lam: float) -> int:
        threshold, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= self.rng.random()
            if p <= threshold:
                return k
            k += 1

    @staticmethod
    def _write(path: Path, rows: list[dict[str, object]]) -> None:
        with path.open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("data/raw"))
    ap.add_argument("--assets", type=int, default=400)
    ap.add_argument("--days", type=int, default=730)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    Generator(args.assets, args.days, args.seed).run(args.out)


if __name__ == "__main__":
    main()
