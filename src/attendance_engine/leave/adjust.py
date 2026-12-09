"""BR-07: the single place that enforces adjustment ORDER.

medical removal (BR-04) -> credits on the post-medical denominator -> percentage (eligibility/percent).
Credits are applied only to ABSENT slots that medical removal did not remove, in this order:
bereavement (uncapped, outside the duty caps, Q-06) -> placement (uncapped) -> sports/NCC/NSS duty
(10% cap on post-medical conducted).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence

from config import rules
from attendance_engine.counting.period_counter import SlotMark


@dataclass(frozen=True)
class Adjustments:
    """Per-student, as-of-date approved leave, already resolved from the ledger."""
    medical_dates: frozenset = frozenset()
    bereavement_dates: frozenset = frozenset()  # BR-06, up to BEREAVE_MAX_DAYS consecutive days
    placement_dates: frozenset = frozenset()   # BR-06, final-year only (validated at command time)
    duty_days: frozenset = frozenset()         # BR-05, the semester-wide pool already cut to DUTY_CAP_DAYS


def br04_medical_removal(slots: Sequence[SlotMark], medical_dates: frozenset) -> set[int]:
    """Indices of slots removed from BOTH attended and conducted.

    Candidates are conducted slots inside approved medical windows, absent ones first, then
    chronological (Q-12). Cap is floor(MEDICAL_CAP_PCT% of conducted0) periods (Q-02, D-02).
    """
    conducted0 = sum(m.weight for m in slots)
    cap = rules.MEDICAL_CAP_PCT * conducted0 // 100
    cand = sorted((i for i, m in enumerate(slots) if m.date in medical_dates),
                  key=lambda i: (slots[i].attended, slots[i].date, slots[i].period_no))
    removed, used = set(), 0
    for i in cand:
        if used + slots[i].weight <= cap:
            removed.add(i)
            used += slots[i].weight
    return removed


def credit_absent(slots: Sequence[SlotMark], excluded: set[int], dates: frozenset,
                  cap: int | None = None) -> set[int]:
    """Indices of absent, not-yet-excluded slots on `dates` to credit as attended, chronological.
    `cap` limits the credited PERIODS (a slot is skipped if it would overshoot)."""
    credited, used = set(), 0
    for i, m in enumerate(slots):
        if i in excluded or m.attended or m.date not in dates:
            continue
        if cap is not None and used + m.weight > cap:
            continue
        credited.add(i)
        used += m.weight
    return credited


def adjusted_counts(slots: Sequence[SlotMark], adj: Adjustments) -> tuple[int, int]:
    """Return (conducted, attended) after the BR-07 ordered adjustments."""
    removed = br04_medical_removal(slots, adj.medical_dates)
    conducted1 = sum(m.weight for i, m in enumerate(slots) if i not in removed)
    attended = sum(m.weight for i, m in enumerate(slots) if i not in removed and m.attended)

    done = set(removed)                                            # a slot is credited at most once
    bereavement = credit_absent(slots, done, adj.bereavement_dates)  # BR-06, uncapped, no duty cap
    done |= bereavement
    placement = credit_absent(slots, done, adj.placement_dates)    # BR-06, uncapped
    done |= placement
    duty = credit_absent(slots, done, adj.duty_days,               # BR-05, 10% of post-medical conducted
                         cap=rules.DUTY_CAP_PCT * conducted1 // 100)
    attended += sum(slots[i].weight for i in bereavement | placement | duty)
    return conducted1, attended
