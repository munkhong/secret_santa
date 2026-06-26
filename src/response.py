""" API Response model """

from __future__ import annotations

from pydantic import BaseModel

from model import DrawInfoItem, FamilyRecord, HistoryEntry, MemberRecord, Violation


class MemberDetail(MemberRecord):
    history: list[HistoryEntry]


class ValidateResponse(BaseModel):
    violations: list[Violation]
    valid: bool


class StatusResponse(BaseModel):
    current_year: int
    history_window: int
    members_count: int
    draw_info: list[DrawInfoItem]


class SetupResponse(BaseModel):
    members: list[MemberRecord]
    families: list[FamilyRecord]
    draw_info: list[DrawInfoItem]
    current_year: int


class DrawsResponse(BaseModel):
    years: list[int]
    current_year: int
