# Agent guide: foundry-fleet-readiness

For an AI coding agent (or a new engineer) picking this repository up cold. The [README](README.md) is
the product overview; this is the working manual. Read it before changing anything.

## What this is

A fleet readiness command center written the way it would be built in Palantir Foundry, running on a
local emulator (there is no Foundry stack; ADR 0001). Messy synthetic extracts go through 20 Foundry-style
Python transforms into Ontology-backing datasets; a FastAPI service emulates the Ontology (objects, links,
Actions, Functions) with OSDK 2.x response shapes over Postgres JSONB; a Next.js app gives readiness
views, Asset 360, a part-transfer planner (exact MILP vs greedy) and a Claude copilot that can only
*propose* Actions for a person to apply.

## Repository map

```
foundry/transforms-python/   Foundry transforms (transforms.api: @transform, Input/Output), real Foundry code
foundry/foundry-local/       local runtime for the transforms.api subset used (Polars + Parquet)
foundry/ontology/            ontology.yaml (object types, links, Actions, Functions) + test vectors
foundry/functions-typescript TypeScript v2 Functions (@osdk/functions); foundry-only/ needs Foundry's generated SDK
foundry/aip/                 AIP agent spec for the copilot
backend/app/ontology/        registry (loads ontology.yaml), store (JSONB objects + edits), query (search,
                             aggregate, links), actions (validation, submission criteria, edits, action log)
backend/app/services/        functions.py (readinessScore etc.), copilot.py (manual Messages API tool loop)
backend/app/domain/          optimizer.py (HiGHS MILP and the greedy baseline)
backend/app/llm/clients.py   Anthropic client + replay/record/scripted clients
backend/app/api/             routes, schemas, deps;  core/ settings, security (personas), metrics, logging
backend/app/pipeline_local.py runs the transforms locally;  seed.py indexes datasets into Postgres
backend/fixtures/golden      copilot golden set;  backend/fixtures/llm  recorded responses (empty: not recorded yet)
data/generators/generate.py  deterministic synthetic world;  data/raw, data/foundry  committed outputs
frontend/                    Next.js 16 app (DESIGN.md = visual system; frontend/AGENTS.md = Next.js notes)
infra/helm, infra/kind, infra/terraform   Helm chart, kind smoke test, Cloud Run
docs/                        architecture, ADRs, benchmarks, eval, foundry-mapping, runbook, security
```

## Commands

`make help` lists everything. Ports: web 3101, API 8101, Postgres 5401.

| Goal | Command |
|---|---|
| Install | `make install` |
| Full stack | `make up` / `make reset` / `make logs` |
| Local dev | `make db data seed`, then `make dev-api` and `make dev-web` |
| Checks | `make check` (lint, mypy strict, unit + integration + web + Functions tests) |
| Measurements | `make bench` (pipeline, API, optimizer), `make eval` (copilot golden set, replay mode) |
| Kubernetes | `make helm-lint`, `make kind-test` |
| Terraform | `make tf-validate` |

## Invariants: do not break these

1. **Numbers come from commands.** README/docs metrics come from `make bench` / `make eval` and live in
   `docs/benchmarks.md`. Rerun after changing anything they measure; never edit a number by hand.
2. **Foundry code stays Foundry-native.** Transforms use only the `transforms.api` surface that
   `foundry-local` implements; Functions use `@osdk/functions`. Check public Palantir docs before using
   any Foundry API you have not seen in this repo, and extend `foundry-local` rather than bypass it.
3. **Synthetic data is byte-for-byte reproducible** (ADR 0006). Change the generator, regenerate, and
   commit the outputs together (`make data` regenerates them; diff before committing).
4. **The copilot only proposes.** It has read-only Ontology tools plus `propose_action`; proposals are
   validated for the signed-in user and applied by a person through the normal Action form. Never give
   it a tool that writes.
5. **Replay is the default LLM mode** (ADR 0005). Tests and CI make no network calls. Live or record mode
   costs money: the owner must approve any recording run (estimate ~$5-12) and sign in themselves
   (`ant auth login` or `ANTHROPIC_API_KEY`). Never put a key in a file.
6. **Every Action is audited** with user, parameters, before/after edits and origin.
7. **Actions enforce submission criteria server-side** (role, stock, state); the UI is not a security boundary.

## Conventions

Python 3.12 with ruff + mypy strict; FastAPI + SQLAlchemy async; Next.js 16 / React 19 / Tailwind v4 /
TanStack Query, Biome; TypeScript strict. Demo personas: `analyst`, `planner`, `commander` (see
`backend/app/core/security.py`). The README and every doc must stay honest about the emulator.

## Current state (2026-12-20)

Built and verified locally (135 Python tests, 85% coverage; 13 web, 19 Functions, 6 Playwright; trivy
clean). Hosted in the private GitHub repo nathaniel-t-stoddard/foundry-fleet-readiness.

Open items:

- Copilot golden-set accuracy is not recorded (needs an approved live recording run, then `make eval`).
- Never run on a real Foundry stack; port path in `docs/foundry-mapping.md`.
- Demo sign-in only (production would use OIDC or Foundry auth via OSDK).
- Object store lacks expression indexes; worlds much larger than 5,000 assets would need them.
- CI passes on GitHub (every job); keep it green.

## How to verify a change

`make lint typecheck test-unit`, then `make db test-integration`, `make test-web`; for UI changes run the
app and `pnpm --dir frontend e2e`; for pipeline/optimizer/API performance changes `make bench`.
