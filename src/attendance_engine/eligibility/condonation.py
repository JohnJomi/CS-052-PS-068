"""BR-09: assign condonation slots in application order (Q-04, diagram B)."""
from __future__ import annotations

from typing import Iterable

from config import rules
from attendance_engine.domain.enums import CourseStatus


def apply_condonations(
    classified: dict[str, tuple[CourseStatus, int]],
    requests: Iterable[str],
) -> dict[str, tuple[CourseStatus, int]]:
    """classified: course_id -> (status, band_fee) from br09_classify.
    requests: course ids in application (command) order.

    A CONDONABLE course with a request takes a slot while fewer than MAX_CONDONED are used
    (-> CONDONED, band fee); further requested condonable courses become DETAINED. A CONDONABLE
    course with no request stays SHORT. Requests for non-condonable courses are ignored.
    """
    result = dict(classified)
    used = 0
    seen = set()
    for cid in requests:
        if cid in seen or cid not in result or result[cid][0] is not CourseStatus.CONDONABLE:
            continue
        seen.add(cid)
        if used < rules.MAX_CONDONED:
            result[cid] = (CourseStatus.CONDONED, result[cid][1])
            used += 1
        else:
            result[cid] = (CourseStatus.DETAINED, 0)
    for cid, (status, _) in list(result.items()):
        if status is CourseStatus.CONDONABLE:
            result[cid] = (CourseStatus.SHORT, 0)
    return result
