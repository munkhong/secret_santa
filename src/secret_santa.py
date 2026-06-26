""" Main secret santa engine """

from __future__ import annotations

import logging
import random
import threading
from collections import Counter

from db import Draws, Families, Members, make_session_factory
from model import AssignmentRecord, DrawRecord, MemberInput, MemberRecord, Violation, ViolationType

logger = logging.getLogger(__name__)


class SecretSanta:
    DEFAULT_HISTORY_WINDOW = 3

    def __init__(self, start_year: int = 2024, history_window: int = DEFAULT_HISTORY_WINDOW) -> None:
        self.history_window = history_window
        self._sf = make_session_factory()
        self.members  = Members(self._sf)
        self.families = Families(self._sf)
        self.draws    = Draws(start_year, self._sf)
        self._draw_lock = threading.Lock()

    @property
    def current_year(self) -> int:
        return self.draws.current_year

    def setup(self, start_year: int, history_window: int, families: list[str], members: list[MemberInput]) -> None:
        """Reset and seed all data in a single transaction."""
        self.history_window = history_window
        logger.info("Setting up engine: year=%d window=%d families=%d members=%d",
                    start_year, history_window, len(families), len(members))
        with self._sf() as s:
            self.members.reset(session=s)
            self.families.reset(session=s)
            self.draws.reset(start_year, session=s)
            name_to_id: dict[str, str] = {}
            for family_name in families:
                name_to_id[family_name] = self.families.add(family_name, session=s).id
            for m in members:
                self.members.add(m.name, name_to_id.get(m.family_name) if m.family_name else None, session=s)
            s.commit()

    def draw(self, *, member_ids: list[str] | None = None) -> DrawRecord:
        """ Draw current and advance next year """
        with self._draw_lock:
            year = self.current_year
            existing = self.draws.get(year)
            if existing is not None:
                logger.debug("Draw for year %d already exists, returning cached result", year)
                return existing

            participants = (
                [self.members.get(mid) for mid in member_ids]
                if member_ids is not None
                else self.members.all()
            )
            logger.info("Drawing for year %d with %d participants", year, len(participants))

            if len(participants) < 2:
                record = DrawRecord(
                    year=year, is_valid=False,
                    error=f"Need at least 2 members; got {len(participants)}.",
                    assignments=[],
                )
                logger.warning("Draw %d failed: not enough participants (%d)", year, len(participants))
            else:
                assignments = self._solve(participants, year)
                record = DrawRecord(
                    year=year,
                    is_valid=assignments is not None,
                    error=None if assignments else f"No valid combination found for {year}.",
                    assignments=assignments or [],
                )
                if assignments:
                    logger.info("Draw %d succeeded: %d assignments", year, len(assignments))
                else:
                    logger.warning("Draw %d failed: no valid combination found", year)

            self.draws.save(record)
            self.draws.advance_year()
            return record

    def validate_draws(self) -> list[Violation]:
        """ Check if any draws have any violations """

        violations: list[Violation] = []
        all_draws = self.draws.all()
        draws_by_year = {d.year: d for d in all_draws}
        logger.info("Validating %d draws", len(all_draws))

        for draw in all_draws:
            if not draw.is_valid:
                violations.append(Violation(
                    type=ViolationType.draw_failed, year=draw.year,
                    detail=draw.error or "Draw failed.",
                ))
                continue

            for assignment in draw.assignments:
                giver, receiver = assignment.giver, assignment.receiver
                if giver.family_id and receiver.family_id and giver.family_id == receiver.family_id:
                    violations.append(Violation(
                        type=ViolationType.same_family, year=draw.year, giver=giver, receiver=receiver,
                        detail=f"share family '{self.families.get_name(giver.family_id) or giver.family_id}'",
                    ))
                for past_year in range(draw.year - self.history_window, draw.year):
                    past_draw = draws_by_year.get(past_year)
                    if past_draw and past_draw.is_valid:
                        for past_assignment in past_draw.assignments:
                            if past_assignment.giver.id == giver.id and past_assignment.receiver.id == receiver.id:
                                violations.append(Violation(
                                    type=ViolationType.repeat_pair,
                                    year=draw.year, past_year=past_year, giver=giver, receiver=receiver,
                                    detail=f"same pairing already occurred in {past_year}",
                                ))

        received_ids = {
            a.receiver.id for draw in all_draws if draw.is_valid for a in draw.assignments
        }
        for m in self.members.all():
            if m.id not in received_ids:
                violations.append(Violation(
                    type=ViolationType.no_santa, member=m,
                    detail="never received a gift in any draw",
                ))

        logger.info("Validation complete: %d violation(s)", len(violations))
        return violations

    def _solve(
        self, participants: list[MemberRecord], year: int
    ) -> list[AssignmentRecord] | None:
        """ Solving a draw """
        logger.debug("Solving assignments for year %d with %d participants", year, len(participants))

        cutoff = year - self.history_window
        recent = self.members.bulk_recent_receivers_for([g.id for g in participants], cutoff)

        def eligible_receivers(giver: MemberRecord, pool: list[MemberRecord], used: frozenset[str]) -> list[MemberRecord]:
            """ Eligible members, if a member has not received, and its a valid receiver for the giver """
            return [r for r in pool if r.id not in used and giver.is_valid_santa(r, recent[giver.id])]

        if any(not eligible_receivers(g, participants, frozenset()) for g in participants):
            """ If any giver doesn't even have any eligible receivers """
            return None

        # Optimization: if any families has more member than the participants, which means there is no solution
        members_per_family = Counter(g.family_id for g in participants if g.family_id)
        if any(count > len(participants) - count for count in members_per_family.values()):
            return None

        # Backtracking
        def backtrack(
            givers: list[MemberRecord],
            remaining: list[MemberRecord],
            used: frozenset[str],
            result: list[AssignmentRecord],
        ) -> list[AssignmentRecord] | None:
            if not givers:
                return result
            giver = givers[0]
            candidates = eligible_receivers(giver, remaining, used)
            random.shuffle(candidates)
            for receiver in candidates:
                outcome = backtrack(
                    givers[1:],
                    [r for r in remaining if r.id != receiver.id],
                    used | {receiver.id},
                    result + [AssignmentRecord(year=year, giver=giver, receiver=receiver)],
                )
                if outcome is not None:
                    return outcome
            return None

        receivers = list(participants)
        random.shuffle(receivers)
        return backtrack(participants, receivers, frozenset(), [])
