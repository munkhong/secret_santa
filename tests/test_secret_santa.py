from collections import Counter

import pytest
from model import (
    DuplicateNameError,
    NotFoundError,
    MemberRecord,
    ViolationType,
)
from model import AssignmentRecord, DrawRecord
from secret_santa import SecretSanta


def make_ss(start_year: int = 2024, window: int = 3) -> SecretSanta:
    return SecretSanta(start_year=start_year, history_window=window)


def add_group(ss: SecretSanta) -> tuple[MemberRecord, MemberRecord, MemberRecord, MemberRecord, MemberRecord, MemberRecord]:
    fam_smith = ss.families.add("Smith")
    fam_jones = ss.families.add("Jones")
    alice = ss.members.add("Alice", family_id=fam_smith.id)
    bob   = ss.members.add("Bob",   family_id=fam_smith.id)
    carol = ss.members.add("Carol", family_id=fam_jones.id)
    dave  = ss.members.add("Dave",  family_id=fam_jones.id)
    eve   = ss.members.add("Eve")
    frank = ss.members.add("Frank")
    return alice, bob, carol, dave, eve, frank


class TestMembers:
    def test_add_returns_member(self) -> None:
        ss = make_ss()
        m = ss.members.add("Alice")
        assert m.name == "Alice"
        assert ss.members.get(m.id).name == "Alice"

    def test_duplicate_name_case_insensitive(self) -> None:
        ss = make_ss()
        ss.members.add("Alice")
        with pytest.raises(DuplicateNameError):
            ss.members.add("alice")

    def test_get_unknown_raises(self) -> None:
        ss = make_ss()
        with pytest.raises(NotFoundError):
            ss.members.get("no-such-id")

    def test_list_excludes_inactive_by_default(self) -> None:
        ss = make_ss()
        m = ss.members.add("Alice")
        ss.members.add("Bob")
        ss.members.remove(m.id)
        active = ss.members.all()
        assert len(active) == 1
        assert active[0].name == "Bob"

    def test_list_includes_inactive_when_requested(self) -> None:
        ss = make_ss()
        m = ss.members.add("Alice")
        ss.members.add("Bob")
        ss.members.remove(m.id)
        assert len(ss.members.all(include_inactive=True)) == 2

    def test_find_by_name_case_insensitive(self) -> None:
        ss = make_ss()
        ss.members.add("Alice")
        assert ss.members.find_by_name("ALICE") is not None
        assert ss.members.find_by_name("nobody") is None

    def test_add_member_with_invalid_family_raises(self) -> None:
        ss = make_ss()
        with pytest.raises(NotFoundError):
            ss.members.add("Alice", family_id="bad-family-id")


class TestFamilies:
    def test_add_family_returns_family(self) -> None:
        ss = make_ss()
        f = ss.families.add("Smith")
        assert f.name == "Smith"
        assert len(f.id) == 36

    def test_duplicate_family_name_raises(self) -> None:
        ss = make_ss()
        ss.families.add("Smith")
        with pytest.raises(DuplicateNameError):
            ss.families.add("smith")

    def test_get_unknown_family_raises(self) -> None:
        ss = make_ss()
        with pytest.raises(NotFoundError):
            ss.families.get("no-such-id")

    def test_get_family_members(self) -> None:
        ss = make_ss()
        f = ss.families.add("Smith")
        alice = ss.members.add("Alice", family_id=f.id)
        bob   = ss.members.add("Bob",   family_id=f.id)
        ss.members.add("Carol")
        members = ss.families.get(f.id).members
        assert {m.id for m in members} == {alice.id, bob.id}

    def test_get_family_members_excludes_inactive(self) -> None:
        ss = make_ss()
        f = ss.families.add("Smith")
        alice = ss.members.add("Alice", family_id=f.id)
        bob   = ss.members.add("Bob",   family_id=f.id)
        ss.members.remove(alice.id)
        members = ss.families.get(f.id).members
        assert len(members) == 1
        assert members[0].id == bob.id

    def test_list_families_sorted(self) -> None:
        ss = make_ss()
        ss.families.add("Zebra")
        ss.families.add("Apple")
        names = [f.name for f in ss.families.all()]
        assert names == ["Apple", "Zebra"]


class TestDraw:
    def test_basic_draw_covers_all_members(self) -> None:
        ss = make_ss(2024)
        alice, bob, carol, dave, eve, frank = add_group(ss)
        result = ss.draw()
        assert result.year == 2024
        all_ids = {alice.id, bob.id, carol.id, dave.id, eve.id, frank.id}
        assert {a.giver.id for a in result.assignments} == all_ids
        assert {a.receiver.id for a in result.assignments} == all_ids

    def test_draw_advances_year(self) -> None:
        ss = make_ss(2024)
        add_group(ss)
        ss.draw()
        assert ss.current_year == 2025

    def test_draw_no_self_giving(self) -> None:
        ss = make_ss(2024)
        add_group(ss)
        result = ss.draw()
        for a in result.assignments:
            assert a.giver.id != a.receiver.id

    def test_draw_no_same_family(self) -> None:
        ss = make_ss(2024)
        alice, bob, carol, dave, eve, frank = add_group(ss)
        smith = {alice.id, bob.id}
        jones = {carol.id, dave.id}
        for _ in range(ss.history_window):
            result = ss.draw()
            for a in result.assignments:
                assert not (a.giver.id in smith and a.receiver.id in smith)
                assert not (a.giver.id in jones and a.receiver.id in jones)

    def test_insufficient_members_returns_invalid_draw(self) -> None:
        ss = make_ss()
        ss.members.add("Alice")
        result = ss.draw()
        assert not result.is_valid
        assert result.error is not None

    def test_get_draw_returns_result(self) -> None:
        ss = make_ss(2024)
        add_group(ss)
        ss.draw()
        draw = ss.draws.get(2024)
        assert draw is not None
        assert draw.year == 2024

    def test_get_draw_missing_year_returns_none(self) -> None:
        ss = make_ss(2024)
        assert ss.draws.get(1999) is None

    def test_list_draws_sorted(self) -> None:
        ss = make_ss(2024)
        add_group(ss)
        for _ in range(3):
            ss.draw()
        assert ss.draws.all_years() == [2024, 2025, 2026]

    def test_history_window_prevents_repeat(self) -> None:
        ss = make_ss(2020)
        add_group(ss)
        results = [ss.draw() for _ in range(SecretSanta.DEFAULT_HISTORY_WINDOW)]
        all_pairs = [(a.giver.id, a.receiver.id) for r in results for a in r.assignments]
        for pair, count in Counter(all_pairs).items():
            assert count == 1, f"Pair {pair} repeated {count} times within the window"


class TestHistoryWindow:
    """Focused tests for the configurable history-window boundary."""

    def _inject_draw(self, ss: SecretSanta, year: int, pairs: list[tuple[str, str]]) -> None:
        ss.draws.save(DrawRecord(
            year=year, is_valid=True,
            assignments=[
                AssignmentRecord(year=year, giver=ss.members.get(g), receiver=ss.members.get(r))
                for g, r in pairs
            ],
        ))

    def test_configurable_window_respected(self) -> None:
        """With window=1, a pair cannot appear in the immediately following year."""
        ss = make_ss(2020, window=1)
        for name in ["A", "B", "C", "D"]:
            ss.members.add(name)
        r1 = ss.draw()  # 2020
        r2 = ss.draw()  # 2021, window=1 blocks all of 2020's pairs
        pairs_2020 = {(a.giver.id, a.receiver.id) for a in r1.assignments}
        pairs_2021 = {(a.giver.id, a.receiver.id) for a in r2.assignments}
        assert pairs_2020.isdisjoint(pairs_2021)

    def test_boundary_year_is_included(self) -> None:
        """Pair from exactly `window` years ago is blocked — verified via forced draw outcome."""
        ss = make_ss(2023, window=2)
        a = ss.members.add("A")
        b = ss.members.add("B")
        c = ss.members.add("C")
        d = ss.members.add("D")
        # Exhaust two of A's three valid receivers across the two years in the window.
        # cutoff = 2023 - 2 = 2021 — draws from 2021 onwards are blocked.
        self._inject_draw(ss, 2021, [(a.id, b.id), (b.id, c.id), (c.id, d.id), (d.id, a.id)])
        self._inject_draw(ss, 2022, [(a.id, c.id), (b.id, d.id), (c.id, a.id), (d.id, b.id)])
        # A is blocked from B(2021) and C(2022) → only valid receiver is D.
        result = ss.draw()
        assert result.is_valid
        a_assign = next(x for x in result.assignments if x.giver.id == a.id)
        assert a_assign.receiver.id == d.id

    def test_beyond_boundary_is_allowed(self) -> None:
        """Pair from `window+1` years ago is NOT blocked — draw still succeeds."""
        ss = make_ss(2023, window=2)
        a = ss.members.add("A")
        b = ss.members.add("B")
        c = ss.members.add("C")
        d = ss.members.add("D")
        # Same window draws: A blocked from B and C for 2023, forced to give to D.
        self._inject_draw(ss, 2021, [(a.id, b.id), (b.id, c.id), (c.id, d.id), (d.id, a.id)])
        self._inject_draw(ss, 2022, [(a.id, c.id), (b.id, d.id), (c.id, a.id), (d.id, b.id)])
        # 2020 is beyond the window (2020 < cutoff 2021). Inject A→D there.
        # If 2020 were incorrectly included A would have NO valid receiver → draw fails.
        self._inject_draw(ss, 2020, [(a.id, d.id), (b.id, a.id), (c.id, b.id), (d.id, c.id)])
        result = ss.draw()
        assert result.is_valid  # 2020 correctly excluded; A→D remains available

    def test_window_zero_never_blocks_repeats(self) -> None:
        """window=0 means no history constraint — consecutive draws both succeed."""
        ss = make_ss(2020, window=0)
        for name in ["A", "B", "C", "D"]:
            ss.members.add(name)
        assert ss.draw().is_valid
        assert ss.draw().is_valid

    def test_window_change_takes_effect_immediately(self) -> None:
        """Reducing history_window unblocks pairs that were previously blocked."""
        ss = make_ss(2023, window=2)
        a = ss.members.add("A")
        b = ss.members.add("B")
        c = ss.members.add("C")
        d = ss.members.add("D")
        # window=2: inject two draws that exhaust A's valid receivers.
        self._inject_draw(ss, 2021, [(a.id, b.id), (b.id, c.id), (c.id, d.id), (d.id, a.id)])
        self._inject_draw(ss, 2022, [(a.id, c.id), (b.id, d.id), (c.id, a.id), (d.id, b.id)])
        # Draw 2023: A forced to give to D (only remaining receiver).
        r1 = ss.draw()
        assert r1.is_valid
        # Now inject 2023 (A→D) and reduce window to 1.
        self._inject_draw(ss, 2023, [(a.id, d.id), (b.id, a.id), (c.id, b.id), (d.id, c.id)])
        ss.history_window = 1
        # window=1 for 2024: only 2023 draw is blocked. A blocked from D only → can give to B or C.
        r2 = ss.draw()
        assert r2.is_valid
        a_assign = next(x for x in r2.assignments if x.giver.id == a.id)
        assert a_assign.receiver.id != d.id
