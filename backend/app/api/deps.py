from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.ontology.actions import ActionService
from app.ontology.registry import Ontology, get_ontology
from app.ontology.store import ObjectStore
from app.services.copilot import Copilot

Session = Annotated[AsyncSession, Depends(get_session)]
OntologyDep = Annotated[Ontology, Depends(get_ontology)]


def get_store(session: Session, ontology: OntologyDep) -> ObjectStore:
    return ObjectStore(session, ontology)


def get_actions(session: Session, ontology: OntologyDep) -> ActionService:
    return ActionService(session, ontology)


async def get_copilot(request: Request) -> Copilot:
    """The copilot is built once data exists; until the first seed, retry on each request."""
    copilot: Copilot | None = getattr(request.app.state, "copilot", None)
    if copilot is None and (builder := getattr(request.app.state, "build_copilot", None)) is not None:
        copilot = await builder()
        request.app.state.copilot = copilot
    if copilot is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No Ontology data yet; run the pipeline and seed job")
    return copilot


Store = Annotated[ObjectStore, Depends(get_store)]
Actions = Annotated[ActionService, Depends(get_actions)]
CopilotDep = Annotated[Copilot, Depends(get_copilot)]
