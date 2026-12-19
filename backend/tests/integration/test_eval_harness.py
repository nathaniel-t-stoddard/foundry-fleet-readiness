from __future__ import annotations

import json

import pytest

from app.evals.run import GOLDEN, _contains_number, _number_forms, expected_for, score_question
from app.ontology.registry import get_ontology
from app.ontology.store import ObjectStore
from app.services.copilot import CopilotResult

pytestmark = pytest.mark.integration


def test_golden_set_shape():
    questions = json.loads(GOLDEN.read_text())
    assert len(questions) == 50 and len({q["id"] for q in questions}) == 50
    assert {q["category"] for q in questions} == {"rollup", "explain", "traverse", "optimize", "propose", "robustness"}
    assert sum(q["featured"] for q in questions) >= 8


def test_number_matching():
    assert _contains_number("The fleet is 81% mission capable.", _number_forms(0.81, "percent"))
    assert _contains_number("There are 1,204 work orders", _number_forms(1204, "number"))
    assert not _contains_number("There are 12 NMCS assets", _number_forms(1, "number"))
    assert _contains_number("score 77.4 (status base 100)", _number_forms(77.4, "number"))


async def test_every_check_computes_against_the_ontology(fresh):
    from app.db.session import get_sessionmaker

    async with get_sessionmaker()() as session:
        store = ObjectStore(session, get_ontology())
        for q in json.loads(GOLDEN.read_text()):
            for check in q["checks"]:
                if check["type"] in ("number", "mentions"):
                    kind, _value = await expected_for(check, store)
                    assert kind in ("number", "mentions", "mentions_any"), q["id"]


async def test_scoring(fresh):
    from app.db.session import get_sessionmaker

    q = {
        "id": "t",
        "category": "rollup",
        "question": "?",
        "expectedTools": ["aggregate_objects"],
        "checks": [{"type": "number", "source": {"kind": "count", "objectType": "Asset", "where": {}}}],
    }
    async with get_sessionmaker()() as session:
        store = ObjectStore(session, get_ontology())
        good = CopilotResult(answer="The fleet has 120 assets.", trace=[{"tool": "aggregate_objects", "ok": True}])
        row = await score_question(q, good, store, 0, 0)
        assert row["answerOk"] and row["toolSelectionOk"]
        wrong_tool = CopilotResult(answer="120", trace=[{"tool": "search_objects", "ok": True}])
        assert not (await score_question(q, wrong_tool, store, 0, 0))["toolSelectionOk"]
        miss = CopilotResult(answer="", replay_miss=True)
        assert not (await score_question(q, miss, store, 0, 0))["answerOk"]
