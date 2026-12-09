"""Event-sourced application ledger (D-06): commands append, attendance is never mutated."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Type, TypeVar

from attendance_engine.domain.enums import ApplicationStatus
from attendance_engine.domain.models import Application, MedicalApplication
from .adjust import Adjustments

A = TypeVar("A", bound=Application)


class ApplicationLedger:
    def __init__(self):
        self.applications: list[Application] = []

    def add(self, cls: Type[A], student_id: str, filed_date: date, **kw) -> A:
        app = cls(id=len(self.applications) + 1, student_id=student_id, filed_date=filed_date,
                  status=ApplicationStatus.ACCEPTED, **kw)
        self.applications.append(app)
        return app

    def accepted(self, cls: Type[A], student_id: str, as_of: date) -> list[A]:
        return [a for a in self.applications
                if isinstance(a, cls) and a.student_id == student_id and a.filed_date <= as_of]

    def adjustments(self, student_id: str, as_of: date) -> Adjustments:
        med = set()
        for a in self.accepted(MedicalApplication, student_id, as_of):
            med.update(a.from_date + timedelta(days=i) for i in range((a.to_date - a.from_date).days + 1))
        return Adjustments(medical_dates=frozenset(med))
