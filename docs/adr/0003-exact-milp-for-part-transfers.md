# 0003. Solve part transfers exactly with a MILP, keep greedy as the baseline

- Status: accepted
- Date: 2026-12-18

## Context

An asset waiting on supply (NMCS) is restored only if every part it waits for can reach its depot
within the planning horizon. Assets compete for the same spares across six depots. Planners do this
by hand, highest priority first and nearest stock first.

## Decision

Model it as a mixed-integer linear program (scipy `milp`, HiGHS):

- a binary variable per asset (restored or not);
- an integer variable per feasible (part, origin, destination) lane;
- maximize mission-weighted restorations, with a small penalty on transit time;
- stock balance per part and depot, and shipments only from a depot's own stock (no multi-hop moves).

The hand method is implemented as `greedy_plan` and reported next to every MILP answer.

## Consequences

- The answer is provably optimal for the model, so it is never worse than greedy. Solve time is
  milliseconds at this size (p95 11 ms over 300 random instances).
- The improvement depends on scarcity. On the seeded demo data the planners tie at 24 and 72 hours
  and the MILP restores 2 more assets at 48 hours. On randomized scarce-stock instances the mean
  value gain is 2.4%, at most 28.9%, and the MILP is strictly better in 23% of cases. The README
  reports these figures as measured, not the best case.
- The UI shows both plans side by side, so planners can see where the optimizer differs and why.
