# Architecture

Fleet readiness has two halves. A **data side** turns messy maintenance, supply and telematics
extracts into a clean Ontology. An **operational side** lets people query that Ontology, see why
assets are down, plan part moves and record decisions as Actions. The diagrams use C4 levels
(context, containers, components) drawn as Mermaid flowcharts so GitHub renders them.

## Level 1: system context

```mermaid
flowchart LR
  analyst["Readiness analyst<br/>(reads, asks the copilot)"]
  planner["Maintenance planner<br/>(moves parts, opens and closes work orders)"]
  commander["Commander<br/>(overrides reported status)"]
  sources[("Source systems<br/>CMMS work orders, ERP inventory,<br/>telematics, mission schedule<br/>(synthetic extracts here)")]
  claude["Claude API<br/>(live or record mode only)"]
  system["Fleet readiness<br/>command center"]

  analyst --> system
  planner --> system
  commander --> system
  sources -- "daily extracts, two work-order sync batches" --> system
  system -. "copilot tool loop" .-> claude
```

## Level 2: containers

```mermaid
flowchart TB
  subgraph browser["Browser"]
    web["Web app<br/>Next.js 16, React 19, TanStack Query<br/>OntologyClient: local REST or OSDK"]
  end
  subgraph runtime["Runtime (Compose, Helm or Cloud Run)"]
    api["API<br/>FastAPI: Ontology emulator, Actions,<br/>Functions, copilot, pipeline views"]
    db[("Postgres 16<br/>objects (JSONB), action log")]
    ds[("Dataset store<br/>Parquet + transaction log<br/>(foundry-local)")]
    job["Pipeline and seed job<br/>generator, 20 transforms, indexer"]
  end
  fixtures[("Replay fixtures<br/>backend/fixtures/llm")]
  claude["Claude API"]

  web -- "JSON over HTTPS, bearer token" --> api
  job -- "writes datasets" --> ds
  job -- "indexes objects" --> db
  api -- "objects, edits, log" --> db
  api -- "builds, lineage (read only)" --> ds
  api -- "replay mode (default)" --> fixtures
  api -. "live / record mode" .-> claude
```

| Container | Responsibility | Scales by |
|---|---|---|
| Web | Pages, forms built from Action metadata, copilot drawer. No server-side data access. | Stateless replicas (HPA in Helm). |
| API | Ontology reads, Action validation and execution, Functions, copilot loop, auth, rate limiting, metrics. | Stateless replicas. Each pod rebuilds the deterministic datasets in an init container for the Pipeline pages. |
| Postgres | System of record for objects and the action log. | Managed Postgres in production (Cloud SQL, Neon); the chart's StatefulSet is for demos and CI. |
| Pipeline and seed job | Builds the datasets and indexes them; keeps objects edited by Actions unless `SEED_RESET=1`. | Runs once per data refresh (Compose service, Helm hook Job, Cloud Run Job). |

## Level 3: API components

```mermaid
flowchart LR
  routes["api/routes.py<br/>OSDK-style endpoints"]
  security["core/security.py<br/>persona JWT, groups"]
  registry["ontology/registry.py<br/>loads ontology.yaml"]
  query["ontology/query.py<br/>where-filter compiler"]
  store["ontology/store.py<br/>search, aggregate, links"]
  actions["ontology/actions.py<br/>parameters, submission criteria, edits, log"]
  functions["services/functions.py<br/>readinessScore, fleetReadinessByDepot,<br/>recommendPartTransfers"]
  optimizer["domain/optimizer.py<br/>MILP (HiGHS) and greedy baseline"]
  copilot["services/copilot.py<br/>manual tool loop, propose-only"]
  llm["llm/clients.py<br/>Anthropic, Replay, Recording, Scripted"]

  routes --> security
  routes --> store
  routes --> actions
  routes --> functions
  routes --> copilot
  store --> query
  store --> registry
  actions --> registry
  functions --> store
  functions --> optimizer
  copilot --> store
  copilot --> functions
  copilot --> actions
  copilot --> llm
```

## Data pipeline

```mermaid
flowchart LR
  raw["raw/*<br/>CSV extracts as delivered:<br/>mixed date formats, depot aliases,<br/>duplicates, late records, sensor glitches"]
  clean["clean/*<br/>conformed codes, parsed timestamps,<br/>deduplicated, quarantined glitches,<br/>incremental work-order log"]
  enriched["enriched/*<br/>health features (MTBF, fault trend),<br/>derived readiness status and score"]
  onto["ontology/*<br/>one backing dataset per object type"]
  objects[("Ontology objects<br/>Postgres")]

  raw --> clean --> enriched --> onto -- "fleet-seed" --> objects
```

- **20 transforms**, each declaring inputs, outputs and data checks (`Check(...)`). A failed check
  fails the build. The Pipeline page shows every build, run and check.
- **Incremental:** `clean_work_order_log` appends only the new sync batch. Everything else
  recomputes from snapshots, which is cheap at this size (see `docs/benchmarks.md`).
- **Readiness logic** lives once in `fleet_readiness/utils/readiness.py`, mirrored in the
  TypeScript Functions. Both are held to the same vectors in `foundry/ontology/test-vectors/readiness.json`.
- **Deterministic:** the generator is seeded with a fixed reference time, so the same seed gives
  byte-identical extracts and datasets in every process (ADR 0006).

## Ontology

```mermaid
erDiagram
  DEPOT ||--o{ ASSET : "assets"
  DEPOT ||--o{ INVENTORY_POSITION : "inventoryPositions"
  DEPOT ||--o{ TECHNICIAN : "technicians"
  DEPOT ||--o{ MISSION : "missions"
  DEPOT ||--o{ TRANSFER_LANE : "outboundLanes"
  ASSET ||--o{ WORK_ORDER : "workOrders"
  PART ||--o{ WORK_ORDER : "awaitingWorkOrders"
  PART ||--o{ INVENTORY_POSITION : "inventoryPositions"
  TECHNICIAN ||--o{ WORK_ORDER : "workOrders"
  WORK_ORDER ||--o{ PART_TRANSFER : "partTransfers"
  PART ||--o{ PART_TRANSFER : "transfers"
```

| Action | Who can submit | What it edits |
|---|---|---|
| `createWorkOrder` | maintenance planner | new WorkOrder; asset status follows |
| `transferPart` | maintenance planner | origin InventoryPosition, new PartTransfer, WorkOrder status |
| `receivePartTransfer` | maintenance planner | PartTransfer, destination InventoryPosition, WorkOrder, Asset |
| `completeWorkOrder` | maintenance planner | WorkOrder, Asset |
| `assignTechnician` | maintenance planner | WorkOrder, Technician load |
| `updateAssetStatus` | commander | Asset reported status, with a justification of at least 15 characters |

Submission criteria run on validate and on apply, server-side, for the signed-in user. The web form
shows the same criteria live as you type (`VALIDATE_ONLY`).

## Copilot: from question to applied change

```mermaid
sequenceDiagram
  actor P as Planner
  participant W as Web app
  participant A as API (copilot loop)
  participant M as Claude (or replay)
  participant O as Ontology store

  P->>W: "Which NMCS assets at FAY can we restore this week?"
  W->>A: POST /api/copilot/chat
  loop until end_turn or 8 steps
    A->>M: messages + read-only tools + propose_action
    M-->>A: tool_use (search, aggregate, run_function...)
    A->>O: run tool as the signed-in user
    O-->>A: rows (treated as data)
    A-->>M: tool_result
  end
  M-->>A: answer + propose_action(transferPart, ...)
  A->>O: VALIDATE_ONLY as the planner
  A-->>W: answer, trace, proposal with validation
  P->>W: Review and apply
  W->>A: POST /actions/transferPart/apply (origin: copilot-proposal)
  A->>O: re-validate, write edits, append to action log
```

The model never writes. Proposals are validated for the user who asked, and applying one is a
normal Action submission by that user, recorded with `origin: copilot-proposal` (ADR 0004).

## Deployment views

| Target | How | Notes |
|---|---|---|
| Laptop | `make up` (Docker Compose) | db, pipeline job, API, web on ports 5401, 8101, 3101. |
| Kubernetes | `infra/helm/fleet-readiness` | Seed Job hook, HPA, PDBs, NetworkPolicy, non-root read-only pods. `make kind-test` installs it on kind and runs `helm test`. |
| Google Cloud | `infra/terraform` | Cloud Run service and seed job, Artifact Registry, Secret Manager, a dedicated service account. Web on Vercel. Managed Postgres (Neon). |
