# 0004. Copilot: a Messages API tool loop that can only propose Actions

- Status: accepted
- Date: 2026-12-18

## Context

The copilot answers readiness questions from Ontology data and suggests changes. It must:

- never change data on its own;
- act with the signed-in user's permissions;
- leave an audit trail;
- run in CI and in a public demo without API keys or cost.

## Options

1. **Claude Managed Agents.** Anthropic hosts the agent loop and a sandbox. Little code to own, and
   a good fit for long-running agents with files and code execution. But tools here are calls into
   our own API on behalf of a specific user, every proposal needs our validation in the loop, and
   deterministic replay for CI means owning each request.
2. **SDK tool runner.** Less loop code, but replay and per-step permission checks would be hooks
   around a loop we don't control.
3. **Manual tool loop on the Messages API.** We send the request, run tools, and decide when to stop.

## Decision

Option 3, in `services/copilot.py`:

- model `claude-opus-5-5` with adaptive thinking and explicit effort; server-side refusal fallbacks
  (`fallbacks: "default"`); streaming with the final message assembled by the SDK;
- strict tool schemas with `tool_choice` auto; six tools: five read-only, plus `propose_action`;
- tools run as the signed-in user. `propose_action` runs `VALIDATE_ONLY` and returns the result.
  Applying a proposal is a normal Action submission by the user, logged with `origin: copilot-proposal`;
- tool results are passed as `tool_result` blocks and the prompt says to treat them as data;
- at most 8 steps per turn, with thinking blocks passed back unchanged;
- an `LLMClient` interface with live, record, replay and scripted implementations (ADR 0005).

## Consequences

- Planted instructions in object data can't cause writes, because no tool writes
  (`test_instructions_planted_in_object_data_cannot_change_anything`).
- We own retries, step limits and context size. That is more code than Managed Agents, but each
  piece is tested.
- The same design maps directly onto an AIP agent with read-only tools and confirmation-required
  Actions (`foundry/aip/readiness-copilot.md`).
