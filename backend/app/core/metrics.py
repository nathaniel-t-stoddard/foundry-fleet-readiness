from __future__ import annotations

from prometheus_client import Counter, Histogram

REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
ACTIONS = Counter("ontology_actions_total", "Action submissions", ["action_type", "outcome"])
COPILOT_TURNS = Counter("copilot_turns_total", "Copilot turns", ["mode", "stop_reason"])
COPILOT_TOKENS = Counter("copilot_tokens_total", "Copilot token usage", ["kind"])
