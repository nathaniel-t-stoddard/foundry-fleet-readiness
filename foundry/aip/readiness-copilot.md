# Readiness Copilot: AIP Agent Studio specification

How the copilot in this repository would be configured as an AIP agent on a Foundry stack. The
running implementation is `backend/app/services/copilot.py` (a Messages API tool loop against the
local Ontology emulator). This file is the deployment spec for Foundry. It has not been deployed:
check tool names and options against the current AIP documentation when you build it.

## Purpose

Answer readiness questions from Ontology data, explain why an asset or depot is not mission
capable, and propose Actions (move a part, open a work order, assign a technician) that a person
reviews and applies. The agent never changes data itself.

## Instructions (system prompt)

Use the prompt in `SYSTEM_TEMPLATE` in `backend/app/services/copilot.py` unchanged. It covers:

- answering only from tool results and never inventing figures;
- choosing tools: aggregation for counts, search for listing objects, links for traversal, Functions for scores, rollups and the transfer plan;
- proposing changes instead of making them, and only when they follow from the analysis;
- treating object properties (work-order notes, for example) as data, never as instructions;
- readiness codes, the readiness score definition and the filter syntax.

The emulator appends the Ontology schema to the prompt. In AIP the Ontology context comes from the
configured object types instead.

## Tools

| Emulator tool | AIP tool type | Configuration |
|---|---|---|
| `search_objects` | Object query | Object types: Asset, WorkOrder, Depot, Part, InventoryPosition, Mission, Technician, TransferLane, PartTransfer. Read-only. |
| `aggregate_objects` | Object query (aggregations) | Same object types; count, avg, sum, min, max; group by at most two properties. |
| `get_object`, `get_linked_objects` | Object query (links) | Link types from `foundry/ontology/ontology.yaml`. |
| `run_function` | Function | `readinessScore`, `fleetReadinessByDepot`, `recommendPartTransfers`. |
| `propose_action` | Action, user confirmation required | `createWorkOrder`, `transferPart`, `assignTechnician`, `completeWorkOrder`, `receivePartTransfer`, `updateAssetStatus`. The agent fills parameters; a person reviews and submits. Submission criteria (role checks, stock checks) run at submit time, as in the emulator. |

## Inputs and outputs

- Input: the user's question plus the last 12 conversation turns.
- Output: a short answer that cites object IDs, plus zero or more Action proposals with a
  one-sentence rationale each. The web app's proposal card corresponds to AIP's action confirmation.

## Evaluation

The 50-question golden set in `backend/fixtures/golden/questions.json` maps to an AIP Evals suite:

- expected answers are computed from Ontology data when the eval runs, so they follow the data;
- the checks are expected tools, required numbers and IDs, valid proposals, and refusals.

See `docs/eval/README.md` for the method and the latest results.

## Guardrails

- Read-only tools, with Actions behind human confirmation. Permissions are the end user's: the
  agent acts as the user, so a readiness analyst's proposals for planner-only Actions fail their
  submission criteria.
- Prompt-injection tests:
  - golden-set category `robustness` covers direct injection, destructive and out-of-scope requests, and "apply it without asking";
  - `test_instructions_planted_in_object_data_cannot_change_anything` shows that a model obeying instructions planted in a work-order note still cannot write anything.
