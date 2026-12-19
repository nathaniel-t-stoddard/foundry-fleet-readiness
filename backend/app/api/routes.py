from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import Actions, CopilotDep, OntologyDep, Session, Store
from app.api.schemas import (
    AggregateRequest,
    ApplyActionRequest,
    ChatRequest,
    ExecuteFunctionRequest,
    ObjectPage,
    SearchRequest,
    TokenRequest,
    TokenResponse,
)
from app.core.config import Settings, get_settings
from app.core.metrics import ACTIONS, COPILOT_TOKENS, COPILOT_TURNS
from app.core.security import PERSONAS, CurrentUser, issue_token
from app.db.models import ActionLog
from app.services.functions import FUNCTIONS, execute_function

auth = APIRouter(prefix="/api/auth", tags=["auth"])
ontology_router = APIRouter(prefix="/api/v2/ontology", tags=["ontology"])
copilot_router = APIRouter(prefix="/api/copilot", tags=["copilot"])
pipeline_router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])

SettingsDep = Annotated[Settings, Depends(get_settings)]


# --- auth ---------------------------------------------------------------------------------------


@auth.get("/personas")
async def personas() -> list[dict[str, Any]]:
    return [u.model_dump() for u in PERSONAS.values()]


@auth.post("/token", response_model=TokenResponse, response_model_by_alias=True)
async def token(body: TokenRequest, settings: SettingsDep) -> TokenResponse:
    if settings.auth_mode != "demo":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Persona tokens are disabled; use the identity provider")
    user = PERSONAS[body.persona]
    return TokenResponse(access_token=issue_token(user, settings), user=user.model_dump())


@auth.get("/me")
async def me(user: CurrentUser) -> dict[str, Any]:
    return user.model_dump()


# --- ontology metadata ------------------------------------------------------------------------------


@ontology_router.get("")
async def ontology_metadata(ontology: OntologyDep, _: CurrentUser) -> dict[str, Any]:
    return {
        "apiName": ontology.api_name,
        "displayName": ontology.display_name,
        "objectTypes": [
            {
                "apiName": ot.api_name,
                "displayName": ot.display_name,
                "pluralDisplayName": ot.plural_display_name,
                "description": ot.description,
                "primaryKey": ot.primary_key,
                "titleProperty": ot.title_property,
                "icon": ot.icon,
                "backingDataset": ot.backing_dataset,
                "properties": [
                    {
                        "apiName": p.api_name,
                        "dataType": p.type,
                        "displayName": p.display_name,
                        "description": p.description,
                        "column": p.column,
                    }
                    for p in ot.properties.values()
                ],
                "links": [
                    {
                        "apiName": ln.api_name,
                        "targetObjectType": ln.target,
                        "cardinality": ln.cardinality,
                        "linkType": ln.link_type,
                    }
                    for ln in ontology.links.get(ot.api_name, {}).values()
                ],
            }
            for ot in ontology.object_types.values()
        ],
        "actionTypes": [
            {
                "apiName": at.api_name,
                "displayName": at.display_name,
                "description": at.description,
                "parameters": [
                    {
                        "name": p.name,
                        "dataType": p.type,
                        "required": p.required,
                        "objectType": p.object_type,
                        "allowedValues": p.allowed_values,
                        "min": p.min,
                        "max": p.max,
                        "minLength": p.min_length,
                        "maxLength": p.max_length,
                    }
                    for p in at.parameters.values()
                ],
                "submissionCriteria": [c.get("message") for c in at.submission_criteria],
                "edits": at.edits,
            }
            for at in ontology.action_types.values()
        ],
        "functions": [{"apiName": n, **spec} for n, spec in FUNCTIONS.items()],
    }


# --- objects ----------------------------------------------------------------------------------------


@ontology_router.post("/objects/{object_type}/search", response_model=ObjectPage, response_model_by_alias=True)
async def search_objects(object_type: str, body: SearchRequest, store: Store, _: CurrentUser) -> ObjectPage:
    page = await store.search(
        object_type, body.where, dict(body.order_by or {}), body.page_size, body.page_token, body.select
    )
    return ObjectPage(data=page.data, next_page_token=page.next_page_token, total_count=page.total_count)


@ontology_router.post("/objects/{object_type}/aggregate")
async def aggregate_objects(object_type: str, body: AggregateRequest, store: Store, _: CurrentUser) -> dict[str, Any]:
    rows = await store.aggregate(
        object_type, body.where, body.group_by, [m.model_dump(exclude_none=True) for m in body.metrics]
    )
    return {"data": rows}


@ontology_router.get("/objects/{object_type}/{primary_key}")
async def get_object(object_type: str, primary_key: str, store: Store, _: CurrentUser) -> dict[str, Any]:
    obj = await store.get(object_type, primary_key)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{object_type} {primary_key!r} not found")
    return obj


@ontology_router.get(
    "/objects/{object_type}/{primary_key}/links/{link}", response_model=ObjectPage, response_model_by_alias=True
)
async def linked_objects(
    object_type: str,
    primary_key: str,
    link: str,
    store: Store,
    _: CurrentUser,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=1000)] = 100,
    order_by: Annotated[str | None, Query(alias="orderBy")] = None,
) -> ObjectPage:
    order = None
    if order_by:
        prop, _sep, direction = order_by.partition(":")
        order = {prop: "desc" if direction == "desc" else "asc"}
    page = await store.linked(object_type, primary_key, link, page_size=page_size, order_by=order)
    return ObjectPage(data=page.data, next_page_token=page.next_page_token, total_count=page.total_count)


# --- actions ----------------------------------------------------------------------------------------


@ontology_router.post("/actions/{action_type}/apply")
async def apply_action(
    action_type: str, body: ApplyActionRequest, actions: Actions, user: CurrentUser
) -> dict[str, Any]:
    validate_only = body.options.mode == "VALIDATE_ONLY"
    try:
        out = await actions.apply(action_type, user, body.parameters, validate_only=validate_only, origin=body.origin)
    except Exception:
        ACTIONS.labels(action_type, "rejected").inc()
        raise
    if not validate_only:
        ACTIONS.labels(action_type, "applied").inc()
    if body.options.return_edits == "NONE":
        out.pop("edits", None)
    return out


@ontology_router.get("/actions/log")
async def action_log(
    session: Session,
    _: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    action_type: Annotated[str | None, Query(alias="actionType")] = None,
) -> dict[str, Any]:
    stmt = select(ActionLog).order_by(ActionLog.id.desc()).limit(limit)
    if action_type:
        stmt = stmt.where(ActionLog.action_type == action_type)
    rows = (await session.scalars(stmt)).all()
    return {
        "data": [
            {
                "id": r.id,
                "actionType": r.action_type,
                "user": r.username,
                "parameters": r.parameters,
                "status": r.status,
                "edits": r.edits,
                "message": r.message,
                "origin": r.origin,
                "createdAt": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


# --- functions ------------------------------------------------------------------------------------


@ontology_router.post("/functions/{function_name}/execute")
async def run_function(
    function_name: str, body: ExecuteFunctionRequest, store: Store, _: CurrentUser
) -> dict[str, Any]:
    return {"value": await execute_function(store, function_name, body.parameters)}


# --- copilot --------------------------------------------------------------------------------------


@copilot_router.post("/chat")
async def chat(
    body: ChatRequest, copilot: CopilotDep, store: Store, actions: Actions, user: CurrentUser
) -> dict[str, Any]:
    result = await copilot.chat([m.model_dump() for m in body.messages], store, actions, user)
    COPILOT_TURNS.labels(result.mode, "miss" if result.replay_miss else (result.stop_reason or "none")).inc()
    for kind in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        COPILOT_TOKENS.labels(kind).inc(result.usage.get(kind, 0))
    return result.to_dict()


@copilot_router.get("/suggestions")
async def suggestions(settings: SettingsDep, copilot: CopilotDep, _: CurrentUser) -> dict[str, Any]:
    """Questions with recorded responses (so they work in the offline demo)."""
    golden = settings.llm_fixtures_dir.parent / "golden" / "questions.json"
    questions = json.loads(golden.read_text()) if golden.exists() else []
    recorded = (
        {json.loads(p.read_text()).get("question") for p in settings.llm_fixtures_dir.glob("*.json")}
        if settings.llm_fixtures_dir.exists()
        else set()
    )
    featured = [q for q in questions if q.get("featured")]
    return {
        "mode": copilot.client.mode,
        "promptVersion": copilot.prompt_version,
        "questions": [
            {"id": q["id"], "question": q["question"], "category": q["category"], "recorded": q["question"] in recorded}
            for q in featured
        ],
    }


# --- pipeline ---------------------------------------------------------------------------------------


def _read_json(path: Path) -> Any:
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{path.name} not found; run the pipeline build first")
    return json.loads(path.read_text())


@pipeline_router.get("/builds")
async def builds(
    settings: SettingsDep, _: CurrentUser, limit: Annotated[int, Query(ge=1, le=50)] = 10
) -> dict[str, Any]:
    reports_dir = settings.dataset_root / "_reports"
    files = (
        sorted((p for p in reports_dir.glob("*.json") if p.name != "latest.json"), reverse=True)[:limit]
        if reports_dir.exists()
        else []
    )
    return {"data": [json.loads(p.read_text()) for p in files]}


@pipeline_router.get("/lineage")
async def lineage(settings: SettingsDep, _: CurrentUser) -> dict[str, Any]:
    data: dict[str, Any] = _read_json(settings.dataset_root / "_lineage.json")
    return data


@pipeline_router.get("/datasets")
async def datasets(settings: SettingsDep, _: CurrentUser) -> dict[str, Any]:
    from foundry_local.store import DatasetStore

    store = DatasetStore(settings.dataset_root)
    out = []
    for path in store.list_datasets():
        txns = store.transactions(path)
        out.append(
            {
                "path": path,
                "transactions": len(txns),
                "lastTransaction": txns[-1] if txns else None,
                "rows": store.scan(path).select("*").collect().height,
            }
        )
    return {"data": out}
