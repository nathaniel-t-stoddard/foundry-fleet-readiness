# 0005. Replay recorded model responses by default

- Status: accepted
- Date: 2026-12-18

## Context

CI, the public demo and reviewers' laptops should exercise the real copilot code path without an
API key, network access or cost, and give the same answers every time.

## Decision

`LLM_MODE` selects the client:

| Mode | Behavior |
|---|---|
| `replay` (default) | Serves recorded responses from `backend/fixtures/llm`. Each is keyed by the prompt version, the conversation's user messages and the tool calls (with their inputs) so far. Tool results are not part of the key. |
| `record` | Calls the API and writes fixtures. |
| `live` | Calls the API only. |

The prompt version is a hash of the system prompt and tool schemas, so any prompt change invalidates
old fixtures instead of silently mixing them. A replay miss returns a clear message, never a guess.

## Consequences

- The eval gate in CI is free and deterministic once fixtures are recorded.
- Keying on the tool-call sequence instead of tool-result values keeps fixtures valid when data
  changes slightly, as long as the model's path is the same
  (`test_record_then_replay_is_robust_to_tool_result_changes`).
- Recording costs money and needs the owner's credentials (`make eval-record` asks first).
- The public demo answers only the recorded questions. The suggestion chips show which are recorded.
