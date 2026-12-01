"""Correlations a decision may use on the shared PDI.

The other project also writes here. Its correlation starts with SYN-E2E-2026.
A decision reads the change seed (SYN-CHG-, SYN-OPEN-, SYN-REL-, SYN-INC-)
and this build (E2E-INC-, E2E-PRB-, and a scenario change thread). Signal (c)
uses the change list the caller passes. A decision passes the live rows.
The same filter drops an empty correlation and the other project's marker.
"""

from __future__ import annotations

from typing import Any

from e2e.scenario_records import THREAD_ID

SEED_PREFIXES = ("SYN-CHG-", "SYN-OPEN-", "SYN-REL-", "SYN-INC-")
OTHER_PROJECT = "SYN-E2E-2026"
# Service users of the other project. Doctor names them when they write.
OTHER_PROJECT_USERS = (
    "syn.svc.e2e_incident",
    "syn.svc.e2e_problem",
    "syn.svc.e2e_change",
    "syn.svc.e2e_approver",
)


def decision_correlation_allowed(correlation: str) -> bool:
    """True for a seed prefix or this build. False for the other project."""
    text = correlation.strip()
    if not text or text.startswith(OTHER_PROJECT):
        return False
    if text.startswith(SEED_PREFIXES):
        return True
    if text.startswith("E2E-INC-") or text.startswith("E2E-PRB-"):
        return True
    return THREAD_ID.fullmatch(text) is not None


def select_decision_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop rows a decision must ignore. A row with no correlation is dropped."""
    kept: list[dict[str, Any]] = []
    for row in rows:
        correlation = str(row.get("correlation_id") or row.get("key") or "")
        if decision_correlation_allowed(correlation):
            kept.append(row)
    return kept
