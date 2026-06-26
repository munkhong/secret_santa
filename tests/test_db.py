import pytest
from sqlalchemy.orm import Session, sessionmaker

from model import (
    AssignmentRecord,
    DrawInfoItem,
    DrawRecord,
    DuplicateNameError,
    NotFoundError,
    MemberRecord,
)
from db import Draws, Families, Members, make_session_factory


@pytest.fixture
def sf() -> sessionmaker[Session]:
    return make_session_factory()


@pytest.fixture
def members(sf: sessionmaker[Session]) -> Members:
    return Members(sf)


@pytest.fixture
def families(sf: sessionmaker[Session]) -> Families:
    return Families(sf)


@pytest.fixture
def draws(sf: sessionmaker[Session]) -> Draws:
    return Draws(2024, sf)


def _draw(year: int, giver: MemberRecord, receiver: MemberRecord, *, valid: bool = True) -> DrawRecord:
    return DrawRecord(
        year=year,
        is_valid=valid,
        assignments=[AssignmentRecord(year=year, giver=giver, receiver=receiver)],
    )


class TestMembers:
    def test_add_returns_record(self, members: Members) -> None:
        m = members.add("Alice")
        assert m.name == "Alice"
        assert m.active

    def test_add_duplicate_name_raises(self, members: Members) -> None:
        members.add("Alice")
        with pytest.raises(DuplicateNameError):
            members.add("alice")

    def test_add_bad_family_id_raises(self, members: Members) -> None:
        with pytest.raises(NotFoundError):
            members.add("Alice", family_id="nonexistent")

    def test_get_returns_member(self, members: Members) -> None:
        m = members.add("Alice")
        assert members.get(m.id).name == "Alice"

    def test_get_unknown_raises(self, members: Members) -> None:
        with pytest.raises(NotFoundError):
            members.get("bad-id")

    def test_find_returns_none_when_missing(self, members: Members) -> None:
        assert members.find("bad-id") is None

    def test_find_by_name_case_insensitive(self, members: Members) -> None:
        members.add("Alice")
        assert members.find_by_name("ALICE") is not None
        assert members.find_by_name("unknown") is None

    def test_all_excludes_inactive_by_default(self, members: Members) -> None:
        m = members.add("Alice")
        members.remove(m.id)
        assert members.all() == []

    def test_all_includes_inactive_when_requested(self, members: Members) -> None:
        m = members.add("Alice")
        members.remove(m.id)
        assert len(members.all(include_inactive=True)) == 1

    def test_all_sorted_alphabetically(self, members: Members) -> None:
        for name in ["Zara", "alice", "Bob"]:
            members.add(name)
        result = [m.name for m in members.all()]
        assert result == sorted(result, key=str.lower)

    def test_remove_deactivates(self, members: Members) -> None:
        m = members.add("Alice")
        members.remove(m.id)
        found = members.find(m.id)
        assert found is not None
        assert found.active is False

    def test_remove_purge_deletes(self, members: Members) -> None:
        m = members.add("Alice")
        members.remove(m.id, purge=True)
        assert members.find(m.id) is None

    def test_remove_unknown_raises(self, members: Members) -> None:
        with pytest.raises(NotFoundError):
            members.remove("bad-id")

    def test_bulk_recent_receivers_for(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2023, alice, bob))
        assert bob in members.bulk_recent_receivers_for([alice.id], cutoff=2023)[alice.id]

    def test_bulk_recent_receivers_excludes_before_cutoff(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2022, alice, bob))
        assert members.bulk_recent_receivers_for([alice.id], cutoff=2023)[alice.id] == frozenset()

    def test_bulk_recent_receivers_excludes_invalid_draws(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2023, alice, bob, valid=False))
        assert members.bulk_recent_receivers_for([alice.id], cutoff=2023)[alice.id] == frozenset()

    def test_reset_clears_all(self, members: Members) -> None:
        members.add("Alice")
        members.reset()
        assert members.all() == []


class TestFamilies:
    def test_add_returns_record(self, families: Families) -> None:
        f = families.add("Smith")
        assert f.name == "Smith"

    def test_add_duplicate_raises(self, families: Families) -> None:
        families.add("Smith")
        with pytest.raises(DuplicateNameError):
            families.add("smith")

    def test_get_returns_family(self, families: Families) -> None:
        f = families.add("Smith")
        assert families.get(f.id).name == "Smith"

    def test_get_unknown_raises(self, families: Families) -> None:
        with pytest.raises(NotFoundError):
            families.get("bad-id")

    def test_get_name_returns_none_when_missing(self, families: Families) -> None:
        assert families.get_name("bad-id") is None

    def test_all_sorted_alphabetically(self, families: Families) -> None:
        for name in ["Zara", "alpha", "Beta"]:
            families.add(name)
        result = [f.name for f in families.all()]
        assert result == sorted(result, key=str.lower)

    def test_family_members_included(self, families: Families, members: Members) -> None:
        f = families.add("Smith")
        members.add("Alice", family_id=f.id)
        assert len(families.get(f.id).members) == 1

    def test_reset_clears_all(self, families: Families) -> None:
        families.add("Smith")
        families.reset()
        assert families.all() == []


class TestDraws:
    def test_current_year(self, draws: Draws) -> None:
        assert draws.current_year == 2024

    def test_advance_year(self, draws: Draws) -> None:
        draws.advance_year()
        assert draws.current_year == 2025

    def test_get_returns_none_when_missing(self, draws: Draws) -> None:
        assert draws.get(2024) is None

    def test_save_and_get(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2024, alice, bob))
        result = draws.get(2024)
        assert result is not None
        assert result.year == 2024
        assert result.is_valid
        assert len(result.assignments) == 1

    def test_save_replaces_existing(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        carol = members.add("Carol")
        draws.save(_draw(2024, alice, bob))
        draws.save(_draw(2024, alice, carol))
        result = draws.get(2024)
        assert result is not None
        assert result.assignments[0].receiver.name == "Carol"

    def test_all_years_ordered(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        for year in [2022, 2023, 2024]:
            draws.save(_draw(year, alice, bob))
        assert draws.all_years() == [2022, 2023, 2024]

    def test_draw_info(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2024, alice, bob))
        assert draws.draw_info() == [DrawInfoItem(year=2024, is_valid=True)]

    def test_history_for_as_giver(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2024, alice, bob))
        history = draws.history_for(alice.id)
        assert len(history) == 1
        gave_to = history[0].gave_to
        assert gave_to is not None
        assert gave_to.id == bob.id
        assert history[0].received_from is None

    def test_history_for_as_receiver(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2024, alice, bob))
        history = draws.history_for(bob.id)
        received_from = history[0].received_from
        assert received_from is not None
        assert received_from.id == alice.id
        assert history[0].gave_to is None

    def test_history_excludes_invalid_draws(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2024, alice, bob, valid=False))
        assert draws.history_for(alice.id) == []

    def test_reset_clears_draws_and_resets_year(self, members: Members, draws: Draws) -> None:
        alice = members.add("Alice")
        bob = members.add("Bob")
        draws.save(_draw(2024, alice, bob))
        draws.reset(start_year=2020)
        assert draws.all() == []
        assert draws.current_year == 2020
