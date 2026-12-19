# 0006. Synthetic data must be byte-for-byte reproducible

- Status: accepted
- Date: 2026-12-19

## Context

Every figure in the README comes from `make bench` and `make eval` on generated data. If the data
changes between runs, so do the figures, and nobody can reproduce them.

A real bug showed this. Two clean deployments with the same seed reported different optimizer
results (35 vs 33 restored, then 33 vs 32). The generator looped over a Python `set` of asset
types. Python randomizes string hashing per process, so the random draws for inventory levels were
consumed in a different order on every run.

## Decision

- The generator uses a fixed reference time (`AS_OF`) and a seeded RNG, and never iterates over
  sets or other unordered collections without sorting.
- Transforms that deduplicate use stable sorts (`maintain_order=True`), so a tie can't change
  which record wins.
- Float aggregates are rounded (6 decimals) before later steps round them again for display.
  Otherwise parallel summation noise (about 1e-13) can flip a rounded MTBF by 0.1 hours.
- `test_generator_is_reproducible_across_processes` generates the same world under two different
  `PYTHONHASHSEED` values and requires identical bytes.

## Consequences

- All 28 datasets were identical across four builds with different hash seeds.
- Compose, kind and Cloud Run deployments of the same seed show the same numbers as `docs/benchmarks.md`.
