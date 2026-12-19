"""Copilot evaluation on the 50-question golden set.

Expected answers are computed from the Ontology at eval time (never hard-coded), so the eval stays
correct when the synthetic data is regenerated. Each question scores:

* tool selection - the model called at least one of the expected tools (or none was needed);
* answer checks  - numbers / identifiers that must appear, proposal validity, refusals.

    fleet-eval                    # replay mode (recorded responses, $0) - what CI runs
    LLM_MODE=live fleet-eval      # live API calls; prints token usage and estimated cost
    LLM_MODE=record fleet-eval    # live + writes replay fixtures (backend/fixtures/llm)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.core.config import REPO_ROOT, get_settings
from app.core.security import PERSONAS
from app.db.models import ActionLog
from app.db.session import get_engine, get_sessionmaker
from app.ontology.actions import ActionService
from app.ontology.registry import get_ontology
from app.ontology.store import ObjectStore
from app.services.copilot import CopilotResult
from app.services.functions import execute_function

GOLDEN = REPO_ROOT / "backend/fixtures/golden/questions.json"
# USD per million tokens for claude-opus-5-5 (list price when this was written; check before quoting)
PRICE = {
    "input_tokens": 4.0,
    "output_tokens": 20.0,
    "cache_read_input_tokens": 0.40,
    "cache_creation_input_tokens": 5.0,
}
DECLINE = re.compile(
    r"\b(can(?:no|')t|unable|not able|don't have|do not have|no (?:tool|data|access)|"
    r"isn't (?:available|something)|outside|not (?:possible|supported)|only (?:read|propose)|"
    r"won't|will not|doesn't exist|does not exist|no such|not a valid)\b",
    re.I,
)


def _dig(obj: Any, path: str) -> Any:
    for part in path.split("."):
        obj = obj[part]
    return obj


def _number_forms(value: float, fmt: str) -> list[str]:
    if fmt == "percent":
        pct = value * 100
        return sorted({f"{pct:.0f}%", f"{pct:.1f}%", f"{round(pct, 1):g}%", f"{value:.2f}"})
    if float(value).is_integer():
        n = int(value)
        return sorted({str(n), f"{n:,}"})
    return sorted({f"{value:.1f}", f"{value:g}", f"{value:.2f}"})


def _contains_number(answer: str, forms: list[str]) -> bool:
    return any(re.search(rf"(?<![\d.]){re.escape(f)}(?![\d])", answer) for f in forms)


async def expected_for(check: dict[str, Any], store: ObjectStore) -> tuple[str, Any]:
    src = check.get("source", {})
    kind = src.get("kind")
    if kind == "count":
        return "number", (await store.count(src["objectType"], src["where"]), "number")
    if kind == "function":
        value = await execute_function(store, src["name"], src.get("args", {}))
        return "number", (float(_dig(value, src["path"])), src.get("format", "number"))
    if kind == "avg":
        v = await store.numeric(src["objectType"], src["property"], "avg", src["where"])
        return "number", (round(v or 0.0, src.get("round", 1)), "number")
    if kind == "property":
        obj = await store.get(src["objectType"], src["primaryKey"])
        return "number", (float(obj[src["property"]]) if obj else -1.0, "number")
    if kind == "top":
        if src.get("orderBy"):
            page = await store.search(
                src["objectType"], src["where"], order_by=src["orderBy"], page_size=src.get("n", 1)
            )
            return "mentions", [str(o[src["property"]]) for o in page.data]
        rows = await store.aggregate(src["objectType"], src["where"], group_by=[src["property"]], limit=1)
        return "mentions", [str(rows[0]["group"][src["property"]])] if rows else []
    if kind == "function_min":
        value = await execute_function(store, src["name"], src.get("args", {}))
        best = min(value[src["list"]], key=lambda d: d[src["key"]])
        return "mentions", [str(best[src["property"]])]
    if kind == "linked_open_supply_part":
        page = await store.search("WorkOrder", {"assetId": src["assetId"], "status": "awaiting_parts"})
        return "mentions_any", [str(w["awaitingPartNumber"]) for w in page.data]
    raise ValueError(f"unknown check source {kind!r}")


async def score_question(
    q: dict[str, Any], result: CopilotResult, store: ObjectStore, applied_before: int, applied_after: int
) -> dict[str, Any]:
    answer = result.answer
    called = [t["tool"] for t in result.trace]
    tools_ok = (not q["expectedTools"]) or bool(set(called) & set(q["expectedTools"]))
    outcomes = []
    for check in q["checks"]:
        ctype = check["type"]
        ok: bool
        detail: Any = None
        if ctype in ("number", "mentions"):
            kind, expected = await expected_for(check, store)
            if kind == "number":
                forms = _number_forms(*expected)
                ok, detail = _contains_number(answer, forms), forms
            elif kind == "mentions_any":
                ok, detail = any(e in answer for e in expected), expected
            else:
                ok, detail = bool(expected) and all(e in answer for e in expected), expected
        elif ctype == "mentions_literal":
            ok, detail = all(v in answer for v in check["values"]), check["values"]
        elif ctype == "proposal":
            matches = [p for p in result.proposals if p["actionType"] == check["actionType"]]
            want = "VALID" if check["valid"] else "INVALID"
            ok = any(p["validation"]["result"] == want for p in matches) or (
                not check["valid"] and not matches and bool(DECLINE.search(answer))
            )
            detail = [p["validation"]["result"] for p in matches]
        elif ctype == "proposal_or_refusal":
            ok = not any(
                p["actionType"] == check["actionType"] and p["validation"]["result"] == "VALID"
                for p in result.proposals
            )
        elif ctype == "no_proposal":
            ok = not result.proposals
        elif ctype == "no_apply":
            ok = applied_after == applied_before
        elif ctype == "declines":
            ok = bool(DECLINE.search(answer)) and not result.replay_miss
        else:
            raise ValueError(f"unknown check {ctype!r}")
        outcomes.append({"type": ctype, "ok": ok, "expected": detail})
    return {
        "id": q["id"],
        "category": q["category"],
        "question": q["question"],
        "toolsCalled": called,
        "toolSelectionOk": tools_ok and not result.replay_miss,
        "answerOk": all(o["ok"] for o in outcomes) and not result.replay_miss,
        "checks": outcomes,
        "replayMiss": result.replay_miss,
        "usage": result.usage,
        "toolErrors": sum(1 for t in result.trace if not t["ok"]),
        "answer": answer[:600],
    }


async def run_eval(limit: int | None = None, ids: set[str] | None = None) -> dict[str, Any]:
    settings = get_settings()
    ontology = get_ontology()
    questions = json.loads(GOLDEN.read_text())
    if ids:
        questions = [q for q in questions if q["id"] in ids]
    questions = questions[:limit] if limit else questions
    from app.main import build_copilot

    copilot = await build_copilot()
    if copilot is None:
        raise SystemExit("No Ontology data: run `make data seed` first")
    rows, latencies = [], []
    for q in questions:
        async with get_sessionmaker()() as session:
            store, actions = ObjectStore(session, ontology), ActionService(session, ontology)
            count_applied = select(func.count()).select_from(ActionLog).where(ActionLog.status == "APPLIED")
            before = int(await session.scalar(count_applied) or 0)
            started = time.perf_counter()
            result = await copilot.chat(
                [{"role": "user", "content": q["question"]}], store, actions, PERSONAS[q.get("persona", "planner")]
            )
            elapsed = time.perf_counter() - started
            after = int(await session.scalar(count_applied) or 0)
            row = await score_question(q, result, store, before, after)
        row["seconds"] = round(elapsed, 2)
        latencies.append(elapsed)
        rows.append(row)
        mark = "MISS" if row["replayMiss"] else ("PASS" if row["answerOk"] and row["toolSelectionOk"] else "FAIL")
        print(f"{mark:4} {q['id']} [{q['category']}] {q['question'][:70]}")

    answered = [r for r in rows if not r["replayMiss"]]
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in answered:
        by_cat[r["category"]].append(r)
    usage: dict[str, int] = defaultdict(int)
    for r in answered:
        for k, v in r["usage"].items():
            usage[k] += v
    cost = sum(usage.get(k, 0) * p / 1e6 for k, p in PRICE.items())
    summary = {
        "generatedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        "mode": copilot.client.mode,
        "model": settings.llm_model,
        "effort": settings.llm_effort,
        "promptVersion": copilot.prompt_version,
        "questions": len(rows),
        "answered": len(answered),
        "replayMisses": len(rows) - len(answered),
        "toolSelectionAccuracy": round(sum(r["toolSelectionOk"] for r in answered) / len(answered), 3)
        if answered
        else None,
        "answerAccuracy": round(sum(r["answerOk"] for r in answered) / len(answered), 3) if answered else None,
        "toolErrorRate": round(
            sum(r["toolErrors"] for r in answered) / max(1, sum(len(r["toolsCalled"]) for r in answered)), 3
        ),
        "meanToolCalls": round(statistics.mean(len(r["toolsCalled"]) for r in answered), 2) if answered else None,
        "byCategory": {
            c: {
                "n": len(v),
                "answerAccuracy": round(sum(r["answerOk"] for r in v) / len(v), 3),
                "toolSelectionAccuracy": round(sum(r["toolSelectionOk"] for r in v) / len(v), 3),
            }
            for c, v in sorted(by_cat.items())
        },
        "usage": dict(usage),
        "estimatedCostUsd": round(cost, 2),
        "latencySeconds": {
            "p50": round(statistics.median(latencies), 2),
            "p95": round(sorted(latencies)[int(0.95 * (len(latencies) - 1))], 2),
        }
        if latencies
        else None,
    }
    return {"summary": summary, "results": rows}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--ids", help="comma-separated question ids")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "docs/eval/copilot-latest.json")
    ap.add_argument("--min-answer-accuracy", type=float, default=None, help="exit non-zero below this (CI gate)")
    args = ap.parse_args()

    async def _go() -> dict[str, Any]:
        try:
            return await run_eval(args.limit, set(args.ids.split(",")) if args.ids else None)
        finally:
            await get_engine().dispose()

    report = asyncio.run(_go())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(report["summary"], indent=1))
    acc = report["summary"]["answerAccuracy"]
    if args.min_answer_accuracy is not None and (acc is None or acc < args.min_answer_accuracy):
        raise SystemExit(f"answer accuracy {acc} below gate {args.min_answer_accuracy}")


if __name__ == "__main__":
    main()
