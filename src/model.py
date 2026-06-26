""" Model representation """

from __future__ import annotations

import uuid
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NotFoundError(Exception): ...
class DuplicateNameError(Exception): ...


class MemberRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    family_id: str | None = None
    family_name: str | None = None
    active: bool = True

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, MemberRecord):
            return NotImplemented
        return self.id == other.id

    def __hash__(self) -> int:
        return hash(self.id)

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Member name cannot be empty.")
        return v

    def is_valid_santa(
        self, other: MemberRecord, recent_receivers: frozenset[MemberRecord] = frozenset()
    ) -> bool:
        if self.id == other.id:
            return False
        if self.family_id and other.family_id and self.family_id == other.family_id:
            return False
        return other not in recent_receivers


class FamilyRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    members: list[MemberRecord] = []


class AssignmentRecord(BaseModel):
    year: int
    giver: MemberRecord
    receiver: MemberRecord


class DrawRecord(BaseModel):
    year: int
    is_valid: bool
    error: str | None = None
    assignments: list[AssignmentRecord] = []


class DrawInfoItem(BaseModel):
    year: int
    is_valid: bool


class HistoryEntry(BaseModel):
    year: int
    gave_to: MemberRecord | None = None
    received_from: MemberRecord | None = None


class MemberInput(BaseModel):
    name: str
    family_name: str | None = None


class ViolationType(str, Enum):
    same_family = "same_family"
    repeat_pair = "repeat_pair"
    draw_failed = "draw_failed"
    no_santa    = "no_santa"


class Violation(BaseModel):
    type: ViolationType
    detail: str
    year: int | None = None
    past_year: int | None = None
    giver: MemberRecord | None = None
    receiver: MemberRecord | None = None
    member: MemberRecord | None = None
