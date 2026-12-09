"""BR-07: the single place that enforces adjustment ORDER.

medical removal (BR-04) -> credits on the post-medical denominator -> percentage (eligibility/percent).
Credits (bereavement, placement, duty) are added by later steps of this module.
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


def adjusted_counts(slots: Sequence[SlotMark], adj: Adjustments) -> tuple[int, int]:
    """Return (conducted, attended) after the BR-07 ordered adjustments."""
    removed = br04_medical_removal(slots, adj.medical_dates)
    kept = [m for i, m in enumerate(slots) if i not in removed]
    return sum(m.weight for m in kept), sum(m.weight for m in kept if m.attended)
