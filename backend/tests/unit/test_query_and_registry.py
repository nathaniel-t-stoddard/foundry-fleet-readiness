from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from sqlalchemy.dialects import postgresql

from app.ontology.query import compile_where, match_in_memory
from app.ontology.registry import OntologyError, _parse, load_ontology

ONTOLOGY = Path(__file__).resolve().parents[3] / "foundry/ontology/ontology.yaml"


@pytest.fixture(scope="module")
def onto():
    return load_ontology(ONTOLOGY)


def test_ontology_loads_with_bidirectional_links(onto):
    assert {"Asset", "Depot", "WorkOrder", "Part", "InventoryPosition", "Mission", "Technician"} <= set(
        onto.object_types
    )
    to_depot = onto.link("Asset", "depot")
    assert (to_depot.target, to_depot.cardinality, to_depot.source_property) == ("Depot", "ONE", "depotId")
    back = onto.link("Depot", "assets")
    assert (back.target, back.cardinality, back.target_property) == ("Asset", "MANY", "depotId")
    assert onto.action_type("transferPart").parameters["quantity"].max == 50
    assert "Asset (pk assetId)" in onto.describe_for_llm()


def test_ontology_rejects_bad_definitions():
    raw = yaml.safe_load(ONTOLOGY.read_text())
    raw["linkTypes"].append(
        {"apiName": "bad", "from": "Asset", "to": "Depot", "foreignKey": "nope", "fromLinkName": "x", "toLinkName": "y"}
    )
    with pytest.raises(OntologyError, match="no property nope"):
        _parse(raw)
    raw = yaml.safe_load(ONTOLOGY.read_text())
    raw["objectTypes"][0]["primaryKey"] = "missing"
    with pytest.raises(OntologyError, match="primary key"):
        _parse(raw)


def _sql(onto, where):
    clause = compile_where(onto.object_type("Asset"), where)
    return str(clause.compile(dialect=postgresql.dialect()))


def test_compile_uses_bound_parameters(onto):
    sql = _sql(
        onto, {"depotId": {"$in": ["TAC", "x'); DROP TABLE ontology_objects;--"]}, "readinessScore": {"$lt": 50}}
    )
    assert "DROP TABLE" not in sql
    assert "%(" in sql  # values are parameters, never inlined


def test_unknown_property_and_operator_rejected(onto):
    with pytest.raises(OntologyError, match="no property"):
        _sql(onto, {"depotId; DROP TABLE x": "TAC"})
    with pytest.raises(OntologyError, match="Unsupported operator"):
        _sql(onto, {"depotId": {"$regex": ".*"}})
    with pytest.raises(OntologyError, match="not valid"):
        _sql(onto, {"readinessScore": {"$lt": "fifty"}})
    with pytest.raises(OntologyError, match="too deep"):
        nested: dict = {"depotId": "TAC"}
        for _ in range(12):
            nested = {"$not": nested}
        _sql(onto, nested)


@pytest.mark.parametrize(
    ("where", "expected"),
    [
        ({"depotId": "TAC"}, True),
        ({"depotId": {"$in": ["FAY", "TAC"]}}, True),
        ({"readinessScore": {"$gte": 40, "$lt": 41}}, True),
        ({"readinessScore": {"$gt": 41}}, False),
        ({"$or": [{"depotId": "FAY"}, {"missionCapable": False}]}, True),
        ({"$not": {"readinessStatus": "NMCS"}}, False),
        ({"downSince": {"$isNull": False}}, True),
        ({"assetId": {"$startsWith": "RW-"}}, True),
        ({"assetTypeName": {"$containsAnyTerm": "rotary helicopter"}}, True),
        ({"readinessScore": None}, False),
    ],
)
def test_in_memory_matcher(onto, where, expected):
    obj = {
        "depotId": "TAC",
        "readinessScore": 40.5,
        "missionCapable": False,
        "readinessStatus": "NMCS",
        "downSince": "2026-12-01T00:00:00",
        "assetId": "RW-60-0001",
        "assetTypeName": "Utility Helicopter",
    }
    assert match_in_memory(onto.object_type("Asset"), where, obj) is expected


def test_every_function_points_at_an_implementation_that_exists() -> None:
    import yaml

    from app.core.config import REPO_ROOT

    spec = yaml.safe_load((REPO_ROOT / "foundry/ontology/ontology.yaml").read_text())
    missing = [f["implementation"] for f in spec["functions"] if not (REPO_ROOT / f["implementation"]).is_file()]
    assert missing == []
