#!/bin/sh
# One-shot job: build the Foundry datasets (first run only) and index them as Ontology objects.
# Safe to re-run: an existing build is kept and objects edited by Actions are preserved,
# unless SEED_RESET=1, which drops all objects and the action log before indexing.
set -eu
ROOT="${DATASET_ROOT:-/app/data/foundry}"
if [ -f "$ROOT/_reports/latest.json" ]; then
  echo "pipeline: existing build found in $ROOT, skipping generation"
else
  fleet-pipeline --assets "${FLEET_ASSETS:-400}" --seed "${FLEET_SEED:-7}" --raw /app/data/raw --root "$ROOT"
fi
if [ "${SEED_RESET:-0}" = "1" ]; then fleet-seed --reset; else fleet-seed; fi
