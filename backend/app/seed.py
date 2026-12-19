"""Index ontology backing datasets into the object store (the local analogue of Foundry's
object indexing). Run after a pipeline build.

Edits made through Actions take precedence over datasource values (as with Foundry user edits):
objects modified or created by an action are left untouched on re-index unless ``--reset``.
"""

from __future__ import annotations

import argparse
import asyncio
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import structlog
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, text
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.models import ActionLog, OntologyObject
from app.db.session import get_engine, get_sessionmaker
from app.ontology.registry import Ontology, get_ontology
from foundry_local.store import DatasetStore

log = structlog.get_logger("seed")
BATCH = 1000


def _json_value(v: Any) -> Any:
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def run_migrations() -> None:
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.upgrade(cfg, "head")


async def index_objects(ontology: Ontology, store: DatasetStore, reset: bool = False) -> dict[str, int]:
    counts: dict[str, int] = {}
    async with get_sessionmaker()() as session, session.begin():
        if reset:
            await session.execute(delete(OntologyObject))
            await session.execute(delete(ActionLog))
        for ot in ontology.object_types.values():
            df = store.read(ot.backing_dataset)
            missing = [p.column for p in ot.properties.values() if p.column not in df.columns]
            if missing:
                raise RuntimeError(f"{ot.api_name}: backing dataset lacks columns {missing}")
            rows = []
            for rec in df.select([p.column for p in ot.properties.values()]).iter_rows(named=True):
                props = {p.api_name: _json_value(rec[p.column]) for p in ot.properties.values()}
                rows.append(
                    {
                        "object_type": ot.api_name,
                        "primary_key": str(props[ot.primary_key]),
                        "properties": props,
                        "version": 1,
                        "source": "dataset",
                    }
                )
            for i in range(0, len(rows), BATCH):
                stmt = insert(OntologyObject).values(rows[i : i + BATCH])
                stmt = stmt.on_conflict_do_update(
                    index_elements=["object_type", "primary_key"],
                    set_={"properties": stmt.excluded.properties},
                    where=(OntologyObject.version == 1) & (OntologyObject.source == "dataset"),
                )
                await session.execute(stmt)
            counts[ot.api_name] = len(rows)
            log.info("indexed", object_type=ot.api_name, rows=len(rows))
        await session.execute(text("ANALYZE ontology_objects"))
    return counts


async def _main(reset: bool) -> None:
    settings = get_settings()
    counts = await index_objects(get_ontology(), DatasetStore(settings.dataset_root), reset=reset)
    await get_engine().dispose()
    print({"indexed": counts})


def main() -> None:
    configure_logging(get_settings().log_level, json_logs=False)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reset", action="store_true", help="drop all objects and the action log first")
    ap.add_argument("--skip-migrations", action="store_true")
    args = ap.parse_args()
    if not args.skip_migrations:
        run_migrations()
    asyncio.run(_main(args.reset))


if __name__ == "__main__":
    main()
