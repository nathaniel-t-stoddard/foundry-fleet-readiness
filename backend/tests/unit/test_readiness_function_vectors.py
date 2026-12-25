"""The emulator's readinessScore Function against the shared vectors in foundry/ontology/test-vectors."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.services.functions import fn_readiness_score

VECTORS = json.loads((Path(__file__).resolve().parents[3] / "foundry/ontology/test-vectors/readiness.json").read_text())


class _OneAssetStore:
    def __init__(self, asset: dict[str, Any]) -> None:
        self.asset = asset

    async def get(self, object_type: str, pk: str) -> dict[str, Any] | None:
        return self.asset if object_type == "Asset" and pk == self.asset["assetId"] else None


@pytest.mark.parametrize("case", VECTORS["score"], ids=lambda c: c["name"])
async def test_readiness_score_function_vectors(case: dict[str, Any]) -> None:
    store = _OneAssetStore(
        {
            "assetId": "A-1",
            "readinessStatus": case["status"],
            "mtbfRatio": case["mtbfRatio"],
            "faultTrendRatio": case["faultTrendRatio"],
            "pmOverdueDays": case["pmOverdueDays"],
        }
    )
    value = await fn_readiness_score(store, "A-1")  # type: ignore[arg-type]
    assert value["score"] == case["expected"]
