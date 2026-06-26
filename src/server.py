""" Server router """

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from model import (
    DrawRecord,
    DuplicateNameError,
    FamilyRecord,
    NotFoundError,
    MemberRecord,
)
from request import AddFamilyRequest, AddMemberRequest, SetupRequest
from response import DrawsResponse, MemberDetail, SetupResponse, StatusResponse, ValidateResponse
from secret_santa import SecretSanta

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)

app = FastAPI(title="Secret Santa")

_engine = SecretSanta()


@app.get("/api/status")
def get_status() -> StatusResponse:
    """ Get status for a given year """
    return StatusResponse(
        current_year=_engine.current_year,
        history_window=_engine.history_window,
        members_count=len(_engine.members.all()),
        draw_info=_engine.draws.draw_info(),
    )

@app.post("/api/setup")
def setup(req: SetupRequest) -> SetupResponse:
    """ Setup and seeding """
    _engine.setup(req.start_year, req.history_window, req.families, req.members)
    for _ in range(req.num_years):
        _engine.draw()
    return SetupResponse(
        members=_engine.members.all(),
        families=_engine.families.all(),
        draw_info=_engine.draws.draw_info(),
        current_year=_engine.current_year,
    )

@app.get("/api/families")
def list_families() -> list[FamilyRecord]:
    return _engine.families.all()

@app.post("/api/families", status_code=201)
def add_family(req: AddFamilyRequest) -> FamilyRecord:
    try:
        return _engine.families.add(req.name)
    except DuplicateNameError as e:
        raise HTTPException(409, str(e))

@app.get("/api/families/{family_id}")
def get_family(family_id: str) -> FamilyRecord:
    try:
        return _engine.families.get(family_id)
    except NotFoundError as e:
        raise HTTPException(404, str(e))

@app.get("/api/members")
def list_members() -> list[MemberRecord]:
    return _engine.members.all()

@app.post("/api/members", status_code=201)
def add_member(req: AddMemberRequest) -> MemberRecord:
    try:
        return _engine.members.add(req.name, req.family_id)
    except (DuplicateNameError, NotFoundError) as e:
        raise HTTPException(400, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))

@app.get("/api/members/{member_id}")
def get_member(member_id: str) -> MemberDetail:
    try:
        record  = _engine.members.get(member_id)
        history = _engine.draws.history_for(member_id)
        return MemberDetail(**record.model_dump(), history=history)
    except NotFoundError as e:
        raise HTTPException(404, str(e))

@app.delete("/api/members/{member_id}", status_code=204)
def remove_member(member_id: str) -> None:
    try:
        _engine.members.remove(member_id)
    except NotFoundError as e:
        raise HTTPException(404, str(e))

@app.get("/api/validate")
def validate() -> ValidateResponse:
    violations = _engine.validate_draws()
    return ValidateResponse(violations=violations, valid=len(violations) == 0)

@app.get("/api/draws")
def list_draws() -> DrawsResponse:
    return DrawsResponse(years=_engine.draws.all_years(), current_year=_engine.current_year)

@app.post("/api/draws/next")
def draw_next() -> DrawRecord:
    return _engine.draw()

@app.get("/api/draws/{year}")
def get_draw(year: int) -> DrawRecord:
    result = _engine.draws.get(year)
    if result is None:
        raise HTTPException(404, f"No draw for year {year}.")
    return result

_STATIC = Path(__file__).parent.parent / "static"
app.mount("/", StaticFiles(directory=str(_STATIC), html=True), name="static")
