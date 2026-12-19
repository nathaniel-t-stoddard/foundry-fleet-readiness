"""Integration fixtures: a throwaway Postgres database indexed from a freshly built pipeline.

Requires Postgres (``docker compose up -d db``); tests are skipped when it is unreachable.
``TEST_DATABASE_ADMIN_URL`` points at a database used only to create/drop ``fleet_test``.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ADMIN_URL = os.environ.get("TEST_DATABASE_ADMIN_URL", "postgresql+asyncpg://fleet:fleet@localhost:5401/fleet")
TEST_DB = "fleet_test"
TEST_URL = ADMIN_URL.rsplit("/", 1)[0] + f"/{TEST_DB}"


async def _recreate_db() -> bool:
    engine = create_async_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
            await conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
        return True
    except OSError:
        return False
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not asyncio.run(_recreate_db()):
        pytest.skip("Postgres not reachable; run `docker compose up -d db`")
    tmp = tmp_path_factory.mktemp("world")
    os.environ.update(
        DATABASE_URL=TEST_URL,
        DATASET_ROOT=str(tmp / "foundry"),
        LLM_MODE="replay",
        LLM_FIXTURES_DIR=str(tmp / "fixtures"),
        RATE_LIMIT_PER_MINUTE="100000",
        ENVIRONMENT="test",
    )
    from app.core.config import get_settings
    from app.db.session import get_engine, get_sessionmaker
    from app.ontology.registry import get_ontology

    for cached in (get_settings, get_engine, get_sessionmaker, get_ontology):
        cached.cache_clear()
    from app.pipeline_local import build_world
    from app.seed import run_migrations

    _, reports = build_world(tmp / "raw", tmp / "foundry", assets=120, seed=11)
    assert all(r.status == "SUCCEEDED" for r in reports)
    run_migrations()
    return tmp


@pytest.fixture
async def fresh(world: Path) -> AsyncIterator[None]:
    """Re-index all objects and clear the action log so each mutating test starts from the build."""
    from app.ontology.registry import get_ontology
    from app.seed import index_objects
    from foundry_local.store import DatasetStore

    await index_objects(get_ontology(), DatasetStore(world / "foundry"), reset=True)
    yield


@pytest.fixture
async def app(fresh: None):
    from app.llm.clients import ScriptedClient
    from app.main import create_app
    from app.ontology.registry import get_ontology
    from app.services.copilot import Copilot

    application = create_app()
    application.state.copilot = Copilot(ScriptedClient([]), get_ontology(), "2026-12-15 06:00 UTC")
    return application


@pytest.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def login(client: httpx.AsyncClient, persona: str) -> dict[str, str]:
    r = await client.post("/api/auth/token", json={"persona": persona})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}
