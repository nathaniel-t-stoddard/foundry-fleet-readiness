# Fleet Readiness Command Center

[![ci](https://github.com/nathaniel-t-stoddard/foundry-fleet-readiness/actions/workflows/ci.yml/badge.svg)](https://github.com/nathaniel-t-stoddard/foundry-fleet-readiness/actions/workflows/ci.yml)

![Fleet Readiness Command Center preview: the app beside its headline result](docs/images/social-preview.png)

[Live demo](https://nathaniel-stoddard.com/fleet-readiness) · [Case study](https://nathaniel-stoddard.com/work/foundry-fleet-readiness) · [Portfolio](https://nathaniel-stoddard.com)

An Ontology-driven readiness application for a fleet of aircraft, vehicles and ground equipment
spread across six maintenance depots. It shows which assets are mission capable, explains why the
others aren't, and finds the part transfers that restore the most readiness. Planners act through
reviewed Actions, and an AI copilot can propose those Actions but never apply them.

> **Foundry-native code plus a local emulator; not deployed to a Foundry stack.** The transforms,
> Ontology, Functions, Actions, AIP agent and OSDK client are written in Foundry's shapes and run
> here on a small emulator, so the whole system can be run and tested on a laptop.
> [docs/foundry-mapping.md](docs/foundry-mapping.md) says exactly what is and isn't verified. All
> data is synthetic.

![Readiness by depot](docs/images/dashboard.png)

## The problem

Readiness data lives in three systems that don't agree: maintenance (CMMS work orders), supply
(ERP inventory) and telematics. Status reported by units drifts from what the maintenance record
supports. When an asset is down waiting on parts, planners search for stock depot by depot and
commit transfers one asset at a time, highest priority first. That misses combinations: parts that
would complete several assets elsewhere get spent on one.

## What it does

| | |
|---|---|
| **Pipeline** | 20 Foundry-style transforms clean messy extracts (date formats, depot aliases, duplicate and late records, sensor glitches), derive readiness status and an explainable score, and publish one backing dataset per object type. Data checks fail the build; lineage and runs are visible in the app. |
| **Ontology** | 9 object types, 11 link types and 6 Actions with server-side submission criteria (role, stock, state). The API follows OSDK 2.x shapes: search, aggregate, links, Functions, Actions, action log. |
| **Readiness views** | Fleet strip, depot map and breakdown, supply holds, missions short of assets, and reported-vs-derived status mismatches. |
| **Asset 360** | Readiness facts, a waterfall explaining the score, what-if sliders that call the `readinessScore` Function, and work orders with next actions. |
| **Transfer planner** | An exact mixed-integer program (HiGHS) next to the greedy baseline planners use by hand, with lanes on a map. Planners review and apply transfers one at a time or all at once. |
| **Copilot** | Claude with read-only Ontology tools plus `propose_action`. Proposals are validated for the signed-in user and open the same review form a person would use. |
| **Audit** | Every Action is logged with user, parameters, before/after edits and origin (`user` or `copilot-proposal`). |

| Asset 360 | Reviewing a recommended transfer |
|---|---|
| ![Asset 360](docs/images/asset-360.png) | ![Action review](docs/images/action-review.png) |

## Results

Measured by `make bench` on an M3 Pro laptop, with Postgres in Docker (4 vCPU, 8 GB), on the
seeded synthetic world (400 assets, ~7.9k work orders). Full tables, method and hardware are in
[docs/benchmarks.md](docs/benchmarks.md).

| Measure | Result |
|---|---|
| Pipeline, 5,000 assets (2.4M rows in, 20 transforms) | 0.29 s transform time, 4.9 s end to end including data generation; incremental rebuild 0.16 s |
| Ontology API p95 (search, aggregate, get, link traversal, rollup Function) | 2.9–9.7 ms |
| Transfer optimizer p95, seeded world | 29 ms through the API |
| Optimizer vs greedy, seeded world | 38 vs 36 assets restored at 48 h; tie at 24 h and 72 h |
| Optimizer vs greedy, 300 random scarce-stock instances | mean +2.4% mission-weighted value, p90 +9.1%, max +28.9%; strictly better in 23% of instances; p95 solve 11 ms |
| Copilot, 50-question golden set | Not recorded yet ([docs/eval](docs/eval/README.md)) |
| Tests | 135 Python (85% line coverage on domain, services and Ontology), 13 web unit, 19 Functions, 6 Playwright end-to-end |
| Images | 0 fixable HIGH or CRITICAL vulnerabilities (trivy) |

The optimizer's edge is small when stock is plentiful, as in the demo data. It grows when parts
are scarce and assets need several at once, which is when planners most need help.

## Run it

Requires Docker (or Colima) with Compose.

```bash
make up
```

Then open http://localhost:3101. The API is at http://localhost:8101/docs.

`make up` builds the images, runs the pipeline job (generate extracts, build datasets, index
objects), then starts the API and web app. `make reset` returns to the seeded world.

Things to try:

1. Switch personas (top right). Analysts can read everything; planners move parts and manage work
   orders; commanders override reported status. Every check happens on the server.
2. On **Transfers**, compare the optimized plan with the greedy baseline at 24, 48 and 72 hours,
   then review a recommended transfer. The submission checks update as you edit the form.
3. Apply it, then **Receive** it on **Work orders**: the asset moves from NMCS to NMCM, and both
   Actions appear on **Activity** with their edits.
4. Open the **Copilot**. In replay mode (the default) it answers recorded questions only; with
   `LLM_MODE=live` and your own credentials (`ant auth login` or `ANTHROPIC_API_KEY`) it answers anything.

For development with hot reload: `make install`, `make db`, `make data seed`, then `make dev-api`
and `make dev-web`. `make help` lists every target.

## Architecture

```mermaid
flowchart LR
  src[("Source extracts<br/>CMMS, ERP, telematics,<br/>missions (synthetic)")] --> job["Pipeline job<br/>20 transforms + indexer"]
  job --> ds[("Datasets<br/>Parquet + transactions")]
  job --> db[("Postgres<br/>objects, action log")]
  web["Web<br/>Next.js, OntologyClient"] -- "OSDK-style REST" --> api["API<br/>Ontology, Actions,<br/>Functions, copilot"]
  api --> db
  api --> ds
  api -. "live mode" .-> claude["Claude API"]
  api -- "replay mode" --> fx[("Recorded responses")]
```

C4 diagrams, the Ontology model, the pipeline and the copilot sequence are in
[docs/architecture.md](docs/architecture.md).

| Layer | Stack |
|---|---|
| Pipeline | Python 3.12, Polars, `transforms.api` (Foundry) on a local runtime, Parquet |
| API | FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, Postgres 16 (JSONB), scipy (HiGHS MILP) |
| AI | Anthropic SDK, `claude-opus-5-5`, adaptive thinking, strict tools, manual tool loop, replay/record/live clients |
| Web | Next.js 16, React 19, TypeScript (strict), Tailwind v4, TanStack Query, Radix, d3-geo |
| Foundry | TypeScript v2 Functions (`@osdk/functions`), OSDK 2.x client (`@osdk/client`), AIP agent spec |
| Operations | Docker (distroless web image), Helm, kind, Terraform (Cloud Run, Artifact Registry, Secret Manager), GitHub Actions, Prometheus metrics, OpenTelemetry, structlog |

## Engineering

- **Testing.**
  - Unit and integration tests run against a throwaway Postgres database.
  - Transform tests check results against the generator's ground truth.
  - The TypeScript Functions and the Python twin share one set of test vectors.
  - Playwright tests run against the built containers.
  - A test requires the synthetic data to be byte-identical across processes
    ([ADR 0006](docs/adr/0006-deterministic-synthetic-data.md) explains the bug that motivated it).
- **CI** ([ci.yml](.github/workflows/ci.yml)):
  - lint and strict types, tests with an 80% coverage floor;
  - dependency audits (pip-audit, pnpm audit);
  - image builds with a trivy gate, then end-to-end tests on the Compose stack;
  - the Helm chart installed on kind with `helm test`;
  - terraform validate and gitleaks over the full history;
  - the copilot eval gate in replay mode, which turns on once recordings exist.

  Every job has a time limit, and actions and scanner images are pinned by digest.
- **Security** ([docs/security.md](docs/security.md)):
  - STRIDE threat model; server-side authorization on every Action;
  - propose-only AI, tested against instructions planted in object data;
  - rate limiting, a CORS allowlist and an append-only audit log;
  - non-root, read-only containers and a NetworkPolicy around Postgres.

  The demo sign-in (pick a persona, no password) is called out there as demo-only.
- **Deployment.** Docker Compose locally, a Helm chart for Kubernetes, and Terraform for Cloud
  Run with Secret Manager. See [docs/runbook.md](docs/runbook.md).

## Decisions

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-emulate-foundry-locally.md) | Write Foundry-native code and run it on a local emulator |
| [0002](docs/adr/0002-postgres-jsonb-object-store.md) | Ontology objects as JSONB rows in Postgres, edits kept separate from datasets |
| [0003](docs/adr/0003-exact-milp-for-part-transfers.md) | Exact MILP for part transfers, with greedy reported alongside |
| [0004](docs/adr/0004-copilot-manual-tool-loop.md) | Copilot as a Messages API tool loop that can only propose (Managed Agents considered) |
| [0005](docs/adr/0005-replay-mode-llm.md) | Replay recorded model responses by default |
| [0006](docs/adr/0006-deterministic-synthetic-data.md) | Byte-for-byte reproducible synthetic data |

## Repository layout

```
foundry/
  transforms-python/      Foundry transforms (clean, enriched, Ontology-backing datasets)
  foundry-local/          local runtime for the transforms.api subset used
  ontology/               ontology.yaml (object types, links, Actions, Functions) and test vectors
  functions-typescript/   TypeScript v2 Functions; foundry-only/ needs Foundry's generated SDK
  aip/                    AIP agent specification for the copilot
backend/                  FastAPI Ontology emulator, Actions, Functions, copilot, evals, benchmarks
frontend/                 Next.js app (DESIGN.md explains the visual system)
data/generators/          deterministic synthetic world with ground truth
infra/helm, infra/kind    Helm chart and kind smoke test
infra/terraform           Cloud Run deployment
docs/                     architecture, ADRs, benchmarks, eval, security, runbook, Foundry mapping
```

## Limitations and next steps

- Not run on a Foundry stack. The next step is porting into a Foundry enrollment as described in
  [docs/foundry-mapping.md](docs/foundry-mapping.md).
- Copilot accuracy will be reported once the golden set is recorded against the live API.
- Demo sign-in only; production needs OIDC (or Foundry auth through OSDK).
- The object store has no expression indexes yet; worlds much larger than 5,000 assets would need them.

## Working on this repo

[AGENTS.md](AGENTS.md) is the hand-off guide for AI coding agents and new engineers: a map of the code, the commands, the invariants that must not break, known gaps and how to verify a change. `CLAUDE.md` points Claude Code at it.

## License

[MIT](LICENSE)
