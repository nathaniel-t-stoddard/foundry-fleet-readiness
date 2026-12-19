"""Lateral part-transfer optimisation: restore the most mission-weighted NMCS assets.

An asset waiting on supply (NMCS) is restored only if *every* part it is waiting for can reach its
depot within the planning horizon, either from local stock or by transfer from another depot.
That all-or-nothing coupling across parts and assets is what makes greedy allocation leave readiness
on the table, so we solve it exactly as a mixed-integer linear program (scipy/HiGHS):

    variables   x_a ∈ {0,1}        asset a restored
                y_psd ∈ Z≥0        units of part p moved from depot s to depot d (lane feasible)
    maximise    Σ w_a x_a  −  ε Σ (transit_sd / horizon) y_psd
    subject to  for every part p and depot k:
                Σ_{a at k} q_ap x_a  +  Σ_d y_pkd  −  Σ_s y_psk  ≤  available_pk   (balance)
                Σ_d y_pkd  ≤  available_pk                                  (no transshipment)

The second row ships only from a depot's own stock, so a unit never hops A→B→C and every movement
is one direct lane within the horizon.

``greedy_plan`` is the baseline a planner would do by hand: highest-weight asset first, nearest
stock first, commit only if all parts are found.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

EPSILON = 0.01


@dataclass(frozen=True)
class Demand:
    asset_id: str
    depot: str
    weight: float
    parts: dict[str, int]  # part_number -> qty still needed
    work_orders: dict[str, list[tuple[str | None, int]]] = field(default_factory=dict)  # part -> [(wo_id, qty)]


@dataclass
class Transfer:
    part_number: str
    origin: str
    destination: str
    quantity: int
    transit_hours: float
    work_order_id: str | None = None
    asset_id: str | None = None


@dataclass
class Plan:
    method: str
    restored_assets: list[str]
    weighted_value: float
    transfers: list[Transfer]
    solve_ms: float
    status: str = "optimal"

    @property
    def restored_count(self) -> int:
        return len(self.restored_assets)


def _feasible(lanes: dict[tuple[str, str], float], horizon: float) -> dict[tuple[str, str], float]:
    return {k: v for k, v in lanes.items() if v <= horizon}


def optimize_plan(
    demands: list[Demand],
    available: dict[tuple[str, str], int],  # (depot, part) -> qty available
    lanes: dict[tuple[str, str], float],  # (origin, destination) -> transit hours
    horizon_hours: float,
    time_limit_s: float = 10.0,
) -> Plan:
    started = time.perf_counter()
    feasible = _feasible(lanes, horizon_hours)
    if not demands:
        return Plan("milp", [], 0.0, [], 0.0)

    # transfer variables only where they could matter: origin has stock, destination has demand
    demand_keys = {(d.depot, p) for d in demands for p in d.parts}
    y_index: list[tuple[str, str, str]] = []  # (part, origin, destination)
    for dest, part in sorted(demand_keys):
        for (origin, p2), qty in sorted(available.items()):
            if p2 == part and qty > 0 and origin != dest and (origin, dest) in feasible:
                y_index.append((part, origin, dest))

    n_x, n_y = len(demands), len(y_index)
    c = np.zeros(n_x + n_y)
    c[:n_x] = [-d.weight for d in demands]
    for j, (_, o, dst) in enumerate(y_index):
        c[n_x + j] = EPSILON * feasible[(o, dst)] / max(horizon_hours, 1.0)

    # one balance row per (depot, part) that is touched by demand or transfers
    rows: dict[tuple[str, str], int] = {}
    for d in demands:
        for p in d.parts:
            rows.setdefault((d.depot, p), len(rows))
    for p, o, dst in y_index:
        rows.setdefault((o, p), len(rows))
        rows.setdefault((dst, p), len(rows))
    origins = sorted({(o, p) for p, o, _ in y_index})
    out_rows = {key: len(rows) + i for i, key in enumerate(origins)}
    A = lil_matrix((len(rows) + len(out_rows), n_x + n_y))
    ub = np.zeros(len(rows) + len(out_rows))
    for (depot, part), r in rows.items():
        ub[r] = available.get((depot, part), 0)
    for (depot, part), r in out_rows.items():
        ub[r] = available.get((depot, part), 0)
    for i, d in enumerate(demands):
        for p, q in d.parts.items():
            A[rows[(d.depot, p)], i] += q
    for j, (p, o, dst) in enumerate(y_index):
        A[rows[(o, p)], n_x + j] += 1
        A[rows[(dst, p)], n_x + j] -= 1
        A[out_rows[(o, p)], n_x + j] += 1

    upper_y = [available.get((o, p), 0) for p, o, _ in y_index]
    res = milp(
        c,
        constraints=LinearConstraint(A.tocsr(), -np.inf, ub),
        integrality=np.ones(n_x + n_y),
        bounds=Bounds(np.zeros(n_x + n_y), np.array([1.0] * n_x + upper_y, dtype=float)),
        options={"time_limit": time_limit_s, "disp": False},
    )
    elapsed = (time.perf_counter() - started) * 1000
    if res.x is None:
        return Plan("milp", [], 0.0, [], elapsed, status=f"no solution ({res.message})")

    x = np.round(res.x[:n_x]).astype(int)
    y = np.round(res.x[n_x:]).astype(int)
    restored = [d for d, xi in zip(demands, x, strict=True) if xi == 1]
    flows = [(p, o, dst, int(q)) for (p, o, dst), q in zip(y_index, y, strict=True) if q > 0]
    transfers = _attribute_transfers(restored, flows, feasible)
    return Plan(
        "milp",
        [d.asset_id for d in restored],
        round(sum(d.weight for d in restored), 3),
        transfers,
        round(elapsed, 2),
        status="optimal" if res.status == 0 else "time_limit",
    )


def _attribute_transfers(
    restored: list[Demand], flows: list[tuple[str, str, str, int]], lanes: dict[tuple[str, str], float]
) -> list[Transfer]:
    """Split aggregate flows into per-work-order transfers so each can be applied as an Action."""
    need: dict[tuple[str, str], list[tuple[str, str, int]]] = defaultdict(list)  # (dest, part) -> [(asset, wo, qty)]
    for d in sorted(restored, key=lambda d: -d.weight):
        for p, q in d.parts.items():
            wos: list[tuple[str | None, int]] = d.work_orders.get(p) or [(None, q)]
            for wo, wq in wos:
                need[(d.depot, p)].append((d.asset_id, wo or "", wq))
    out: list[Transfer] = []
    for p, o, dest, q in sorted(flows, key=lambda f: (f[2], f[0], lanes[(f[1], f[2])])):
        remaining = q
        queue = need.get((dest, p), [])
        while remaining > 0 and queue:
            asset, wo, wq = queue[0]
            take = min(wq, remaining)
            out.append(Transfer(p, o, dest, take, lanes[(o, dest)], wo or None, asset))
            remaining -= take
            if take == wq:
                queue.pop(0)
            else:
                queue[0] = (asset, wo, wq - take)
        if remaining > 0:  # surplus movement (should not happen with the epsilon penalty)
            out.append(Transfer(p, o, dest, remaining, lanes[(o, dest)]))
    return out


def greedy_plan(
    demands: list[Demand],
    available: dict[tuple[str, str], int],
    lanes: dict[tuple[str, str], float],
    horizon_hours: float,
) -> Plan:
    started = time.perf_counter()
    feasible = _feasible(lanes, horizon_hours)
    stock = dict(available)
    restored: list[Demand] = []
    transfers: list[Transfer] = []
    for d in sorted(demands, key=lambda d: (-d.weight, sum(d.parts.values()), d.asset_id)):
        tentative = dict(stock)
        moves: list[Transfer] = []
        ok = True
        for p, q in d.parts.items():
            remaining = q
            local = min(remaining, tentative.get((d.depot, p), 0))
            tentative[(d.depot, p)] = tentative.get((d.depot, p), 0) - local
            remaining -= local
            origins = sorted(
                (feasible[(o, d.depot)], o)
                for (o, p2), qty in tentative.items()
                if p2 == p and qty > 0 and o != d.depot and (o, d.depot) in feasible
            )
            for hours, o in origins:
                if remaining == 0:
                    break
                take = min(remaining, tentative[(o, p)])
                tentative[(o, p)] -= take
                remaining -= take
                wo: str | None = (d.work_orders.get(p) or [(None, 0)])[0][0]
                moves.append(Transfer(p, o, d.depot, take, hours, wo, d.asset_id))
            if remaining > 0:
                ok = False
                break
        if ok:
            stock = tentative
            restored.append(d)
            transfers.extend(moves)
    return Plan(
        "greedy",
        [d.asset_id for d in restored],
        round(sum(d.weight for d in restored), 3),
        transfers,
        round((time.perf_counter() - started) * 1000, 2),
    )
