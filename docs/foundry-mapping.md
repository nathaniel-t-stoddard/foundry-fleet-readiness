# Foundry mapping

This repository is **Foundry-native code plus a local emulator. It has not been deployed to a
Foundry stack.** Each Foundry concept below has a local stand-in, so the whole system runs and is
tested on a laptop. The tables say which Foundry pieces were verified and how.

## Component map

| Foundry | In this repository | Local stand-in |
|---|---|---|
| Python transforms repository (`transforms.api`) | `foundry/transforms-python/` (20 transforms: clean, enriched, Ontology-backing) | `foundry/foundry-local/`: a runtime that implements the subset of `transforms.api` this code uses (`@transform.using`, `@incremental`, `Input`/`Output`, lightweight Polars inputs and outputs, `Check` expectations) over Parquet files with transactions |
| Datasets and transactions (SNAPSHOT, APPEND) | dataset paths in `fleet_readiness/paths.py` | `foundry_local.store.DatasetStore`: Parquet files with a transaction log per dataset |
| Data expectations and build checks | `Check(E.col(...).non_null(), ...)` on outputs | the same checks evaluated by the local runner; failures fail the build |
| Data lineage | inputs and outputs declared on each transform | `_lineage.json`, written by the runner and drawn on the Pipeline page |
| Ontology (object types, links, Action types) | `foundry/ontology/ontology.yaml` | `backend/app/ontology/`: the registry loads the YAML, objects are indexed into Postgres JSONB, and Actions run with submission criteria |
| Ontology object indexing (Funnel) | the `ontology_*` transforms produce one backing dataset per object type | `fleet-seed`: indexes the backing datasets into the object store and keeps objects edited by Actions |
| Functions on Objects (TypeScript v2) | `foundry/functions-typescript/src/` | readiness logic shared with Python through `foundry/ontology/test-vectors/readiness.json`; the emulator runs the Python twin |
| Function-backed Actions | `foundry/functions-typescript/src/foundry-only/transferPart.ts` | `backend/app/ontology/actions.py` (same edits) |
| OSDK 2.x (TypeScript) | `frontend/lib/ontology/osdk.ts` | `frontend/lib/ontology/local.ts`. Both implement one `OntologyClient` interface; the OSDK client is used when `NEXT_PUBLIC_FOUNDRY_URL` is set |
| AIP Agent Studio agent | `foundry/aip/readiness-copilot.md` | `backend/app/services/copilot.py` (Messages API tool loop) |
| Workshop / Slate application | `frontend/` (Next.js) | the same app, served locally |

## Verification status

| Piece | Verified how | Not verified |
|---|---|---|
| Transforms | Run end to end under `foundry_local` and checked against the generator's ground truth (`foundry/transforms-python/tests`). | Running inside a Foundry Code Repository. `conda_recipe/meta.yaml` is a template. |
| Incremental transform | `clean_work_order_log` appends the second sync batch only, with a test. | Foundry's incremental semantics beyond APPEND inputs (for example, snapshot fallbacks after a schema change). |
| Ontology spec | The registry validates the YAML (keys, links, Action parameters). API and Action tests run against it. | The YAML is not a Foundry import format; you recreate it in Ontology Manager. |
| TypeScript Functions in `src/functions/` | Type-checked against `@osdk/functions` and unit-tested with the shared test vectors (`pnpm test`). | Publishing and running in Foundry. |
| `src/foundry-only/*.ts` | Written against the OSDK 2.x client API. | Not compiled here: they import the repository's generated `@ontology/sdk`, which only exists in Foundry. |
| Web OSDK client | Compiles against `@osdk/client` 2.107 (`pnpm typecheck`). | Never run against a live stack (OAuth flow, link traversal through `$link`, aggregation result shapes). |
| Copilot as an AIP agent | Spec only. The emulator version is covered by integration tests and the golden-set eval. | Building it in Agent Studio. |

## Moving to a Foundry stack

1. Create a Python transforms repository and copy in `fleet_readiness/`. Point the raw paths at
   your synced source datasets (CMMS work orders, ERP inventory, telematics, mission schedule).
2. Create the object types, links and Actions in Ontology Manager from `ontology.yaml`, backed by
   the `ontology_*` datasets.
3. Create a TypeScript v2 Functions repository. Copy `src/` (including `foundry-only/`) and the
   test vectors.
4. Build the agent from `foundry/aip/readiness-copilot.md`.
5. Build the web app with `NEXT_PUBLIC_FOUNDRY_URL`, `NEXT_PUBLIC_FOUNDRY_CLIENT_ID` and
   `NEXT_PUBLIC_FOUNDRY_ONTOLOGY_RID` set, so it talks to the Ontology through OSDK instead of the emulator.
