"""
Data Storage using SQLAlchemy ORM with an in-memory SQLite database.
"""

from __future__ import annotations

import logging
import sqlite3
import uuid
from typing import Callable, TypedDict, TypeVar

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Integer,
    String,
    create_engine,
    event,
    select,
)
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    joinedload,
    relationship,
    selectinload,
    sessionmaker,
)

from model import (
    AssignmentRecord,
    DrawInfoItem,
    DrawRecord,
    DuplicateNameError,
    FamilyRecord,
    HistoryEntry,
    NotFoundError,
    MemberRecord,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")


class Base(DeclarativeBase):
    pass


class FamilyRow(Base):
    __tablename__: str = "families"

    id:   Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)

    members: Mapped[list[MemberRow]] = relationship("MemberRow", back_populates="family")

    def to_record(self) -> FamilyRecord:
        active = sorted([m.to_record() for m in self.members if m.active], key=lambda m: m.name.lower())
        return FamilyRecord(id=self.id, name=self.name, members=active)


class MemberRow(Base):
    __tablename__: str = "members"

    id:        Mapped[str]        = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name:      Mapped[str]        = mapped_column(String, nullable=False, unique=True)
    family_id: Mapped[str | None] = mapped_column(ForeignKey("families.id", ondelete="SET NULL"), nullable=True)
    active:    Mapped[bool]       = mapped_column(Boolean, nullable=False, default=True)

    family: Mapped[FamilyRow | None] = relationship("FamilyRow", back_populates="members")

    def to_record(self) -> MemberRecord:
        return MemberRecord(
            id=self.id,
            name=self.name,
            family_id=self.family_id,
            family_name=self.family.name if self.family else None,
            active=self.active,
        )


class DrawRow(Base):
    __tablename__: str = "draws"

    year:     Mapped[int]        = mapped_column(Integer, primary_key=True)
    is_valid: Mapped[bool]       = mapped_column(Boolean, nullable=False)
    error:    Mapped[str | None] = mapped_column(String, nullable=True)

    assignments: Mapped[list[AssignmentRow]] = relationship(
        "AssignmentRow", back_populates="draw", cascade="all, delete-orphan"
    )

    def to_record(self) -> DrawRecord:
        return DrawRecord(
            year=self.year,
            is_valid=self.is_valid,
            error=self.error,
            assignments=[a.to_record() for a in self.assignments],
        )


class AssignmentRow(Base):
    __tablename__: str = "assignments"

    year:        Mapped[int] = mapped_column(ForeignKey("draws.year",  ondelete="CASCADE"), primary_key=True)
    giver_id:    Mapped[str] = mapped_column(ForeignKey("members.id",  ondelete="CASCADE"), primary_key=True)
    receiver_id: Mapped[str] = mapped_column(ForeignKey("members.id",  ondelete="CASCADE"), nullable=False)

    draw:     Mapped[DrawRow]   = relationship("DrawRow", back_populates="assignments")
    giver:    Mapped[MemberRow] = relationship("MemberRow", foreign_keys=[giver_id])
    receiver: Mapped[MemberRow] = relationship("MemberRow", foreign_keys=[receiver_id])

    def to_record(self) -> AssignmentRecord:
        return AssignmentRecord(year=self.year, giver=self.giver.to_record(), receiver=self.receiver.to_record())


def make_session_factory():
    """Create a fresh in-memory SQLite engine with its own schema."""
    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_conn: sqlite3.Connection, _: object) -> None:  # pyright: ignore[reportUnusedFunction]
        _ = dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


class _Repo:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf: sessionmaker[Session] = session_factory

    def _run(self, fn: Callable[[Session], T], session: Session | None) -> T:
        """Route fn through an existing session or open a new one and commit."""
        if session is not None:
            return fn(session)
        with self._sf() as s:
            result = fn(s)
            s.commit()
            return result


class Members(_Repo):
    def get(self, member_id: str) -> MemberRecord:
        with self._sf() as s:
            row = s.get(MemberRow, member_id)
            if row is None:
                raise NotFoundError(f"No member with id {member_id!r}.")
            return row.to_record()

    def find(self, member_id: str) -> MemberRecord | None:
        with self._sf() as s:
            row = s.get(MemberRow, member_id)
            return row.to_record() if row else None

    def all(self, *, include_inactive: bool = False) -> list[MemberRecord]:
        with self._sf() as s:
            q = select(MemberRow)
            if not include_inactive:
                q = q.where(MemberRow.active.is_(True))
            rows = s.scalars(q).all()
            return sorted([r.to_record() for r in rows], key=lambda m: m.name.lower())

    def find_by_name(self, name: str) -> MemberRecord | None:
        with self._sf() as s:
            row = s.scalars(
                select(MemberRow).where(MemberRow.name.ilike(name.strip()))
            ).first()
            return row.to_record() if row else None

    def add(self, name: str, family_id: str | None = None, *, session: Session | None = None) -> MemberRecord:
        stripped = name.strip()

        if not stripped:
            raise ValueError("Member name cannot be empty.")

        def _add(s: Session) -> MemberRecord:
            if family_id is not None and s.get(FamilyRow, family_id) is None:
                raise NotFoundError(f"No family with id {family_id!r}.")
            if s.scalars(select(MemberRow).where(MemberRow.name.ilike(stripped))).first():
                raise DuplicateNameError(f"A member named {stripped!r} already exists.")
            row = MemberRow(id=str(uuid.uuid4()), name=stripped, family_id=family_id, active=True)
            s.add(row)
            s.flush()
            logger.info("Added member %r (family_id=%s)", stripped, family_id)
            return row.to_record()

        return self._run(_add, session)

    def remove(self, member_id: str, *, purge: bool = False) -> None:
        with self._sf() as s:
            row = s.get(MemberRow, member_id)
            if row is None:
                raise NotFoundError(f"No member with id {member_id!r}.")
            if purge:
                s.delete(row)
                logger.info("Purged member %r (%s)", row.name, member_id)
            else:
                row.active = False
                logger.info("Deactivated member %r (%s)", row.name, member_id)
            s.commit()

    def bulk_recent_receivers_for(self, giver_ids: list[str], cutoff: int) -> dict[str, frozenset[MemberRecord]]:
        acc: dict[str, set[MemberRecord]] = {gid: set() for gid in giver_ids}
        if not giver_ids:
            return {}
        with self._sf() as s:
            rows = s.scalars(
                select(AssignmentRow)
                .join(DrawRow, DrawRow.year == AssignmentRow.year)
                .where(
                    AssignmentRow.giver_id.in_(giver_ids),
                    AssignmentRow.year >= cutoff,
                    DrawRow.is_valid.is_(True),
                )
                .options(joinedload(AssignmentRow.receiver).joinedload(MemberRow.family))
            ).unique().all()
            for row in rows:
                acc[row.giver_id].add(row.receiver.to_record())
        return {gid: frozenset(receivers) for gid, receivers in acc.items()}

    def reset(self, *, session: Session | None = None) -> None:
        self._run(lambda s: s.query(MemberRow).delete(synchronize_session=False), session)
        logger.info("Reset all members")


class Families(_Repo):
    def get(self, family_id: str) -> FamilyRecord:
        with self._sf() as s:
            row = s.get(FamilyRow, family_id)
            if row is None:
                raise NotFoundError(f"No family with id {family_id!r}.")
            return row.to_record()

    def get_name(self, family_id: str) -> str | None:
        with self._sf() as s:
            row = s.get(FamilyRow, family_id)
            return row.name if row else None

    def all(self) -> list[FamilyRecord]:
        with self._sf() as s:
            rows = s.scalars(select(FamilyRow)).all()
            return sorted([r.to_record() for r in rows], key=lambda f: f.name.lower())

    def add(self, name: str, *, session: Session | None = None) -> FamilyRecord:
        name = name.strip()

        def _add(s: Session) -> FamilyRecord:
            if s.scalars(select(FamilyRow).where(FamilyRow.name.ilike(name))).first():
                raise DuplicateNameError(f"A family named {name!r} already exists.")
            row = FamilyRow(id=str(uuid.uuid4()), name=name)
            s.add(row)
            s.flush()
            logger.info("Added family %r", name)
            return row.to_record()

        return self._run(_add, session)

    def reset(self, *, session: Session | None = None) -> None:
        self._run(lambda s: s.query(FamilyRow).delete(synchronize_session=False), session)
        logger.info("Reset all families")


class _HistoryEntryDict(TypedDict):
    year: int
    gave_to: MemberRecord | None
    received_from: MemberRecord | None


class Draws(_Repo):
    def __init__(self, start_year: int, session_factory: sessionmaker[Session]) -> None:
        super().__init__(session_factory)
        self._current_year: int = start_year

    @property
    def current_year(self) -> int:
        return self._current_year

    def get(self, year: int) -> DrawRecord | None:
        with self._sf() as s:
            row = s.get(DrawRow, year)
            return row.to_record() if row else None

    def all(self) -> list[DrawRecord]:
        with self._sf() as s:
            rows = s.scalars(
                select(DrawRow)
                .order_by(DrawRow.year)
                .options(
                    selectinload(DrawRow.assignments)
                    .selectinload(AssignmentRow.giver)
                    .selectinload(MemberRow.family),
                    selectinload(DrawRow.assignments)
                    .selectinload(AssignmentRow.receiver)
                    .selectinload(MemberRow.family),
                )
            ).all()
            return [r.to_record() for r in rows]

    def all_years(self) -> list[int]:
        with self._sf() as s:
            return [r.year for r in s.scalars(select(DrawRow).order_by(DrawRow.year)).all()]

    def draw_info(self) -> list[DrawInfoItem]:
        with self._sf() as s:
            rows = s.scalars(select(DrawRow).order_by(DrawRow.year)).all()
            return [DrawInfoItem(year=r.year, is_valid=r.is_valid) for r in rows]

    def save(self, record: DrawRecord) -> None:
        with self._sf() as s:
            existing = s.get(DrawRow, record.year)
            if existing:
                logger.debug("Replacing existing draw for year %d", record.year)
                s.delete(existing)
                s.flush()
            row = DrawRow(year=record.year, is_valid=record.is_valid, error=record.error)
            s.add(row)
            s.flush()
            for a in record.assignments:
                s.add(AssignmentRow(year=record.year, giver_id=a.giver.id, receiver_id=a.receiver.id))
            s.commit()
        logger.info(
            "Saved draw year=%d valid=%s assignments=%d%s",
            record.year, record.is_valid, len(record.assignments),
            f" error={record.error!r}" if record.error else "",
        )

    def advance_year(self) -> None:
        self._current_year += 1
        logger.debug("Advanced to year %d", self._current_year)

    def history_for(self, member_id: str) -> list[HistoryEntry]:
        with self._sf() as s:
            rows = s.scalars(
                select(AssignmentRow)
                .join(DrawRow)
                .where(
                    DrawRow.is_valid.is_(True),
                    (AssignmentRow.giver_id == member_id) | (AssignmentRow.receiver_id == member_id),
                )
                .options(
                    selectinload(AssignmentRow.giver).selectinload(MemberRow.family),
                    selectinload(AssignmentRow.receiver).selectinload(MemberRow.family),
                )
                .order_by(AssignmentRow.year)
            ).all()

            entries: dict[int, _HistoryEntryDict] = {}
            for row in rows:
                e = entries.setdefault(
                    row.year, {"year": row.year, "gave_to": None, "received_from": None}
                )
                if row.giver_id == member_id:
                    e["gave_to"] = row.receiver.to_record()
                if row.receiver_id == member_id:
                    e["received_from"] = row.giver.to_record()

            return [HistoryEntry(**e) for e in sorted(entries.values(), key=lambda e: e["year"])]

    def reset(self, start_year: int, *, session: Session | None = None) -> None:
        self._run(lambda s: s.query(DrawRow).delete(synchronize_session=False), session)
        self._current_year = start_year
        logger.info("Reset draws, current year set to %d", start_year)
