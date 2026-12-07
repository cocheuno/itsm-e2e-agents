"""Expected metrics from the scenario script. This module does not read rows.

The live report has its own formulas. The only shared helper is rounding.
"""

from __future__ import annotations

from typing import Any

from e2e.data.rounding import round_metric
from e2e.data.scenario_script import authorities, detections, fixes, holds

_MIXED_RESTORE = (
    "scenario arrival opened_at is simulated and resolved_at is the platform clock"
)
_MIXED_PROBLEM = (
    "incident opened_at is simulated and problem sys_created_on is the platform clock"
)
_MIXED_FIX = "incident opened_at is simulated and change closed_at is the platform clock"
_PLATFORM_CREATED = "both ends are sys_created_on, which is the platform clock"


def seed_expected() -> dict[str, Any]:
    """The seeded world only. Every seeded restore is one simulated hour."""
    expected = _durations(simulated_restore=1.0)
    expected.update(_counts(set()))
    return expected


def run_expected(names: list[str]) -> dict[str, Any]:
    """Count-based metrics for these scenario labels, plus the clock rules."""
    chosen = set(names)
    expected = _durations(simulated_restore=None)
    expected.update(_counts(chosen))
    return expected


def labels_for(names: list[str]) -> list[dict[str, Any]]:
    """Identity rows the measured recall and precision compare against."""
    rows = []
    for item in detections(set(names)):
        rows.append(
            {
                "scenario": item.scenario,
                "ci": item.ci,
                "mechanism": item.mechanism,
                "planted": item.planted,
                "should_open": item.should_open,
            }
        )
    return rows


def _durations(*, simulated_restore: float | None) -> dict[str, Any]:
    if simulated_restore is None:
        restore = _clock("not_measurable", "mixed", None, _MIXED_RESTORE)
    else:
        restore = _clock("number", "simulated", simulated_restore, "")
    return {
        "time_to_restore": restore,
        "time_first_incident_to_problem": _clock(
            "not_measurable", "mixed", None, _MIXED_PROBLEM
        ),
        "time_to_known_error": _clock("platform", "platform", None, _PLATFORM_CREATED),
        "time_problem_to_change": _clock("platform", "platform", None, _PLATFORM_CREATED),
        "time_to_permanent_fix": _clock("not_measurable", "mixed", None, _MIXED_FIX),
    }


def _counts(names: set[str]) -> dict[str, Any]:
    opened = [row for row in detections(names) if row.should_open]
    hits = [row for row in opened if row.records_mechanism]
    planted = [row for row in detections(names) if row.planted]
    found = [row for row in planted if row.should_open]
    confirmed = [row for row in detections(names) if row.confirms]
    matched = [row for row in confirmed if row.records_mechanism]
    decided = [
        row for row in authorities(names) if row.outcome in {"approved", "rejected", "held"}
    ]
    approved = [row for row in decided if row.outcome == "approved"]
    closed = [row for row in approved if row.close]
    failed = [row for row in closed if row.close == "unsuccessful"]
    reasons: dict[str, int] = {}
    for _scenario, reason in holds(names):
        reasons[reason] = reasons.get(reason, 0) + 1
    later = 0
    fix_rows = fixes(names)
    for _scenario, count in fix_rows:
        later += count
    return {
        "recurrence_rate": _rate(later, len(fix_rows)),
        "detection_precision": _rate(len(hits), len(opened)),
        "detection_recall": _rate(len(found), len(planted)),
        "root_cause_accuracy": _rate(len(matched), len(confirmed)),
        "auto_approval_rate": _rate(len(approved), len(decided)),
        "auto_approved_failed_rate": _rate(len(failed), len(closed)),
        "held_cases_by_reason": reasons,
    }


def _rate(chosen: int, population: int) -> float | None:
    if not population:
        return None
    return round_metric(chosen / population)


def _clock(status: str, clock: str, value: float | None, reason: str) -> dict[str, Any]:
    return {"status": status, "clock": clock, "value": value, "reason": reason}
