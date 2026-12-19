from __future__ import annotations

import random
from collections import defaultdict

import pytest

from app.domain.optimizer import Demand, greedy_plan, optimize_plan

LANES = {("A", "B"): 10.0, ("B", "A"): 10.0, ("A", "C"): 30.0, ("C", "A"): 30.0, ("B", "C"): 20.0, ("C", "B"): 20.0}


def _check_feasible(plan, demands, available, lanes, horizon):
    """Every restored asset's parts are covered by local stock plus inbound transfers, no depot overdrawn."""
    by_id = {d.asset_id: d for d in demands}
    need: dict[tuple[str, str], int] = defaultdict(int)
    for aid in plan.restored_assets:
        for p, q in by_id[aid].parts.items():
            need[(by_id[aid].depot, p)] += q
    stock = dict(available)
    shipped: dict[tuple[str, str], int] = defaultdict(int)
    for t in plan.transfers:
        shipped[(t.origin, t.part_number)] += t.quantity
        assert lanes[(t.origin, t.destination)] <= horizon
        stock[(t.origin, t.part_number)] = stock.get((t.origin, t.part_number), 0) - t.quantity
        stock[(t.destination, t.part_number)] = stock.get((t.destination, t.part_number), 0) + t.quantity
    for key, q in need.items():
        stock[key] = stock.get(key, 0) - q
    assert all(v >= 0 for v in stock.values()), stock
    # no transshipment: a depot only ships units it held at the start
    assert all(q <= available.get(k, 0) for k, q in shipped.items()), shipped


def test_milp_beats_greedy_when_parts_are_coupled():
    # One spare P1 at B. Greedy gives it to the heavier asset x, which also needs an unavailable P2,
    # so x is not restored and y (which only needed P1) is starved. MILP restores y.
    demands = [
        Demand("x", "A", 3.0, {"P1": 1, "P2": 1}),
        Demand("y", "C", 2.0, {"P1": 1}),
    ]
    available = {("B", "P1"): 1}
    milp = optimize_plan(demands, available, LANES, horizon_hours=48)
    greedy = greedy_plan(demands, available, LANES, horizon_hours=48)
    assert milp.restored_assets == ["y"]
    assert greedy.restored_assets == ["y"]  # greedy commits only complete kits, so it also finds y here

    # Scarcity: one unit at A and one at B. Greedy spends both on the heaviest asset (needs 2 at A);
    # the optimum ships A's unit to B and B's unit to C, restoring two lighter assets (1.5 + 1.5 > 2.5).
    demands = [
        Demand("heavy", "A", 2.5, {"P1": 2}),
        Demand("l1", "B", 1.5, {"P1": 1}),
        Demand("l2", "C", 1.5, {"P1": 1}),
    ]
    available = {("B", "P1"): 1, ("A", "P1"): 1, ("C", "P1"): 0}
    milp = optimize_plan(demands, available, LANES, horizon_hours=25)
    greedy = greedy_plan(demands, available, LANES, horizon_hours=25)
    assert greedy.restored_assets == ["heavy"]
    assert sorted(milp.restored_assets) == ["l1", "l2"]
    assert milp.weighted_value == pytest.approx(3.0)
    assert greedy.weighted_value == pytest.approx(2.5)
    _check_feasible(milp, demands, available, LANES, 25)


def test_horizon_limits_lanes():
    demands = [Demand("x", "A", 1.0, {"P1": 1})]
    available = {("C", "P1"): 5}
    assert optimize_plan(demands, available, LANES, horizon_hours=20).restored_count == 0
    plan = optimize_plan(demands, available, LANES, horizon_hours=30)
    assert plan.restored_count == 1
    assert [(t.origin, t.destination, t.quantity) for t in plan.transfers] == [("C", "A", 1)]


def test_local_stock_needs_no_transfer():
    demands = [Demand("x", "A", 1.0, {"P1": 2}, {"P1": [("WO-1", 2)]})]
    plan = optimize_plan(demands, {("A", "P1"): 2, ("B", "P1"): 9}, LANES, horizon_hours=48)
    assert plan.restored_assets == ["x"] and plan.transfers == []


def test_transfers_are_attributed_to_work_orders():
    demands = [Demand("x", "A", 1.0, {"P1": 2}, {"P1": [("WO-1", 1), ("WO-2", 1)]})]
    plan = optimize_plan(demands, {("B", "P1"): 2}, LANES, horizon_hours=48)
    assert sorted((t.work_order_id, t.quantity) for t in plan.transfers) == [("WO-1", 1), ("WO-2", 1)]


@pytest.mark.parametrize("seed", range(40))
def test_milp_never_worse_than_greedy_and_always_feasible(seed):
    rng = random.Random(seed)
    depots = ["A", "B", "C"]
    parts = ["P1", "P2", "P3", "P4"]
    demands = [
        Demand(
            f"a{i}",
            rng.choice(depots),
            round(rng.uniform(1, 2.5), 2),
            {p: rng.randint(1, 2) for p in rng.sample(parts, rng.randint(1, 3))},
        )
        for i in range(rng.randint(3, 12))
    ]
    available = {(d, p): rng.randint(0, 2) for d in depots for p in parts}
    horizon = rng.choice([15, 25, 48])
    milp = optimize_plan(demands, available, LANES, horizon)
    greedy = greedy_plan(demands, available, LANES, horizon)
    assert milp.weighted_value >= greedy.weighted_value - 1e-9
    _check_feasible(milp, demands, available, LANES, horizon)
    _check_feasible(greedy, demands, available, LANES, horizon)


def test_no_transshipment_through_empty_depot():
    # A holds the only unit; C needs it but A->C (30h) exceeds the horizon. A->B->C legs are each
    # within the horizon, but B has no stock of its own, so the chain must not be used.
    demands = [Demand("x", "C", 1.0, {"P1": 1})]
    plan = optimize_plan(demands, {("A", "P1"): 1}, LANES, horizon_hours=25)
    assert plan.restored_count == 0
