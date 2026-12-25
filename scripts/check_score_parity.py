"""Check that every Asset's stored readinessScore equals the readinessScore Function's score.

Run against a seeded API (``make db data seed`` then ``make dev-api``):
    uv run --frozen python scripts/check_score_parity.py [--api http://localhost:8101]
Exits non-zero and lists the assets if any score differs.
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Any

import httpx


def _post(client: httpx.Client, url: str, body: dict[str, Any], headers: dict[str, str]) -> Any:
    """POST and return the JSON body, waiting out the API's per-client rate limit (HTTP 429)."""
    for _ in range(10):
        r = client.post(url, json=body, headers=headers)
        if r.status_code != 429:
            return r.raise_for_status().json()
        time.sleep(float(r.headers.get("Retry-After", "5")))
    return r.raise_for_status().json()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8101")
    args = parser.parse_args()
    with httpx.Client(base_url=args.api, timeout=30) as client:
        token = _post(client, "/api/auth/token", {"persona": "analyst"}, {})
        h = {"Authorization": f"Bearer {token['accessToken']}"}
        assets: list[dict[str, object]] = []
        page_token = None
        while True:
            body: dict[str, object] = {"pageSize": 500, "select": ["assetId", "readinessScore"]}
            if page_token:
                body["pageToken"] = page_token
            page = _post(client, "/api/v2/ontology/objects/Asset/search", body, h)
            assets += page["data"]
            page_token = page.get("nextPageToken")
            if not page_token:
                break
        mismatches = []
        for a in assets:
            value = _post(
                client,
                "/api/v2/ontology/functions/readinessScore/execute",
                {"parameters": {"assetId": a["assetId"]}},
                h,
            )["value"]
            if value["score"] != a["readinessScore"]:
                mismatches.append((a["assetId"], a["readinessScore"], value["score"]))
    for asset_id, stored, computed in mismatches:
        print(f"MISMATCH {asset_id}: stored {stored} != function {computed}")
    print(f"{len(assets)} assets checked, {len(mismatches)} mismatches")
    return 1 if mismatches or not assets else 0


if __name__ == "__main__":
    sys.exit(main())
