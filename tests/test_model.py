import pytest
from pydantic import ValidationError

from model import MemberRecord


def test_is_valid_santa_self() -> None:
    alice = MemberRecord(name="Alice", id="a1")
    assert not alice.is_valid_santa(alice)


def test_is_valid_santa_same_family() -> None:
    alice = MemberRecord(name="Alice", family_id="smith", id="a1")
    bob   = MemberRecord(name="Bob",   family_id="smith", id="b1")
    assert not alice.is_valid_santa(bob)


def test_is_valid_santa_different_family() -> None:
    alice = MemberRecord(name="Alice", family_id="smith", id="a1")
    carol = MemberRecord(name="Carol", family_id="jones", id="c1")
    assert alice.is_valid_santa(carol)


def test_is_valid_santa_no_family() -> None:
    alice = MemberRecord(name="Alice", id="a1")
    bob   = MemberRecord(name="Bob",   id="b1")
    assert alice.is_valid_santa(bob)


def test_is_valid_santa_blocked_by_history() -> None:
    alice = MemberRecord(name="Alice", id="a1")
    bob   = MemberRecord(name="Bob",   id="b1")
    assert not alice.is_valid_santa(bob, recent_receivers=frozenset({bob}))  # pyright: ignore[reportUnhashable]


def test_is_valid_santa_not_blocked_by_other_history() -> None:
    alice = MemberRecord(name="Alice", id="a1")
    bob   = MemberRecord(name="Bob",   id="b1")
    carol = MemberRecord(name="Carol", id="c1")
    assert alice.is_valid_santa(bob, recent_receivers=frozenset({carol}))  # pyright: ignore[reportUnhashable]


def test_member_empty_name_raises() -> None:
    with pytest.raises(ValidationError):
        MemberRecord(name="", id="a1")


def test_member_whitespace_name_raises() -> None:
    with pytest.raises(ValidationError):
        MemberRecord(name="   ", id="a1")


def test_member_name_gets_stripped() -> None:
    m = MemberRecord(name="  Alice  ", id="a1")
    assert m.name == "Alice"
