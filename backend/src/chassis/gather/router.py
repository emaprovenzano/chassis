"""``/api/context``: the three steps of ``chassis context`` for the project home.

A model is called only by ``POST /plan`` and ``POST /apply``; the UI first asks the two estimate
routes, shows the numbers and waits for the user's confirmation.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..extraction.runner import ExtractionFailed
from .plan import PlanFailed
from .service import BadSource, GatherService, NoModel, NoPlan

router = APIRouter()


def gather_service(request: Request) -> GatherService:
    service: GatherService = request.app.state.gather
    return service


Gather = Annotated[GatherService, Depends(gather_service)]


class PlanRequest(BaseModel):
    #: Also the sources already dealt with.
    all: bool = False


class SourcesRequest(BaseModel):
    #: Files or folders (markdown and text) the user adds as sources.
    paths: list[str]


def _rows(service: GatherService) -> list[dict[str, str]]:
    return [asdict(row) for row in service.read_plan()]


@router.get("/api/context/scan")
def scan(service: Gather, all: bool = False) -> dict[str, Any]:
    items = [
        {
            "label": i.source.label,
            "kind": i.source.kind,
            "size": i.source.size,
            "guess": i.source.guess,
            "state": i.state,
            "reason": i.source.skipped,
        }
        for i in service.scan(all)
    ]
    return {"items": items, "little": service.little_context(), "sources": service.user_sources()}


@router.put("/api/context/sources")
def set_sources(body: SourcesRequest, service: Gather) -> dict[str, Any]:
    try:
        return {"sources": service.set_sources(body.paths)}
    except BadSource as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/context/plan/estimate")
def estimate_plan(body: PlanRequest, service: Gather) -> dict[str, Any]:
    try:
        return asdict(service.estimate_plan(body.all))
    except NoModel as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/api/context/plan")
async def make_plan(body: PlanRequest, service: Gather) -> dict[str, Any]:
    try:
        await service.plan(body.all)
    except NoModel as exc:
        raise HTTPException(409, str(exc)) from exc
    except (PlanFailed, ExtractionFailed) as exc:
        raise HTTPException(502, f"the model's answer was not usable: {exc}") from exc
    return {"rows": _rows(service), "file": str(service.plan_file)}


@router.get("/api/context/plan")
def read_plan(service: Gather) -> dict[str, Any]:
    try:
        return {"rows": _rows(service), "file": str(service.plan_file)}
    except NoPlan as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/api/context/apply/estimate")
def estimate_apply(service: Gather) -> dict[str, Any]:
    try:
        return asdict(service.estimate_apply())
    except NoPlan as exc:
        raise HTTPException(404, str(exc)) from exc
    except NoModel as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/api/context/apply")
async def apply(service: Gather) -> dict[str, Any]:
    try:
        results = await service.apply()
    except NoPlan as exc:
        raise HTTPException(404, str(exc)) from exc
    except NoModel as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"results": [asdict(r) for r in results]}
