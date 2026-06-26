""" Request models """

from __future__ import annotations

from pydantic import BaseModel

from model import MemberInput
from secret_santa import SecretSanta


class SetupRequest(BaseModel):
    families: list[str] = []
    members: list[MemberInput]
    start_year: int
    num_years: int
    history_window: int = SecretSanta.DEFAULT_HISTORY_WINDOW


class AddFamilyRequest(BaseModel):
    name: str


class AddMemberRequest(BaseModel):
    name: str
    family_id: str | None = None
