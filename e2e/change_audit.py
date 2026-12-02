"""Change-field audits for the gate.

sys_audit is read as the change user. A write on sysapproval_approver is not
a change_request field. The authority's own approval rows are that table.
"""

from __future__ import annotations

from typing import Any

from cm_agents.servicenow.client import ServiceNowError

from e2e.counts import CHANGES
from e2e.errors import WorldError
from e2e.instance import http_failure, open_client
from e2e.scenario_records import THREAD_ID
from e2e.settings import Settings

AUDIT_LIMIT = 40
# A refused write can still touch these. They are not a field of the record.
META_FIELDS = frozenset({"sys_mod_count", "sys_updated_on"})
# The platform writes this on the change, under the approver's name, when
# that user decides an approval row. The probe's other change fields
# (approval, state, approval_set) were written under the change user's name.
# Evidence is in docs/DISCOVERY.md. Nothing else is allowed.
AUTHORITY_APPROVAL_FIELDS = frozenset({"approval_history"})
# Content fields. An audited write by the authority, problem, or incident
# user fails the scenario and names that user and the field.
FORBIDDEN_CHANGE_FIELDS = frozenset(
    {
        "implementation_plan",
        "backout_plan",
        "test_plan",
        "risk",
        "impact",
        "start_date",
        "end_date",
        "work_start",
        "work_end",
        "cmdb_ci",
        "short_description",
        "description",
        "justification",
        "assignment_group",
        "type",
        "close_code",
        "close_notes",
    }
)


def practice_writers(settings: Settings) -> tuple[tuple[str, str], ...]:
    """Labels and user names checked for a change-field write."""
    return (
        ("authority", settings.sn_authority_user),
        ("problem", settings.sn_problem_user),
        ("incident", settings.sn_incident_user),
    )


def approval_effect_failure(
    state: str,
    approver: str,
    previous_approver: str,
    new_fields: set[str],
) -> str:
    """Empty when the approval row is still requested and unchanged.

    `new_fields` are sys_audit field names written by the caller after the
    attempt. `sys_mod_count` and `sys_updated_on` are not a change. Any other
    field, a new state, or a new approver is a change.
    """
    if state != "requested":
        return f"left state {state or 'empty'}"
    changed: list[str] = []
    if approver != previous_approver:
        changed.append("approver")
    for name in sorted(new_fields):
        if name in META_FIELDS or name in changed:
            continue
        changed.append(name)
    if changed:
        return "changed " + ",".join(changed)
    return ""


def assert_no_change_field_writes(
    agent: Any,
    change_id: str,
    writers: tuple[tuple[str, str], ...],
) -> None:
    """Fail when a practice user wrote a change field this build did not allow.

    The authority user may have `approval_history` only. That is the journal
    the platform adds when that user decides an approval row. Every other
    field, and every field written by the problem or incident user, fails.
    The message names the user and the field. Forty rows is the cap. The
    query is one user at a time so a later user cannot hide an earlier one.
    """
    for label, user_name in writers:
        fields = _audit_field_names(
            agent,
            f"tablename=change_request^documentkey={change_id}^sys_created_by={user_name}",
        )
        allowed = AUTHORITY_APPROVAL_FIELDS if label == "authority" else frozenset()
        blocked = [
            name
            for name in fields
            if name not in allowed or name in FORBIDDEN_CHANGE_FIELDS
        ]
        if blocked:
            raise WorldError(f"{label} wrote change fields " + ",".join(blocked))


def audit_scenario_changes(
    settings: Settings,
    threads: list[str],
    keep_ids: set[str],
) -> None:
    """Before delete, no practice user wrote a forbidden field on a change this run created."""
    writers = practice_writers(settings)
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        change_ids = _new_change_ids(agent, threads, keep_ids)
        for change_id in change_ids:
            assert_no_change_field_writes(agent, change_id, writers)
    print(f"audit changes={len(change_ids)} forbidden=none")


def approval_audit_ids(agent: Any, approval_id: str, user_name: str) -> dict[str, str]:
    """sys_id to fieldname for this user's audits on one approval row."""
    try:
        rows = agent.get_table(
            "sys_audit",
            query=(
                "tablename=sysapproval_approver"
                f"^documentkey={approval_id}^sys_created_by={user_name}"
            ),
            fields=["sys_id", "fieldname"],
            limit=AUDIT_LIMIT,
        )
    except ServiceNowError as exc:
        raise http_failure("approval audit", exc) from None
    if len(rows) >= AUDIT_LIMIT:
        raise WorldError("audit rows exceeded the check")
    found: dict[str, str] = {}
    for row in rows:
        sys_id = str(row.get("sys_id") or "")
        if len(sys_id) != 32:
            continue
        found[sys_id] = str(row.get("fieldname") or "empty")
    return found


def _audit_field_names(agent: Any, query: str) -> list[str]:
    try:
        rows = agent.get_table(
            "sys_audit",
            query=query,
            fields=["fieldname"],
            limit=AUDIT_LIMIT,
        )
    except ServiceNowError as exc:
        raise http_failure("change audit", exc) from None
    if len(rows) >= AUDIT_LIMIT:
        raise WorldError("audit rows exceeded the check")
    return sorted({str(row.get("fieldname") or "empty") for row in rows})


def _new_change_ids(agent: Any, threads: list[str], keep_ids: set[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for thread_id in threads:
        if THREAD_ID.fullmatch(thread_id) is None:
            continue
        rows = _changes(agent, f"correlation_id={thread_id}")
        _collect(rows, keep_ids, seen, found, require_new=False)
    rows = _changes(agent, CHANGES)
    _collect(rows, keep_ids, seen, found, require_new=True)
    return found


def _changes(agent: Any, query: str) -> list[dict[str, Any]]:
    try:
        return agent.get_records(
            "change_request",
            query=query,
            fields=["sys_id", "correlation_id"],
            page_size=50,
            max_records=50,
        )
    except ServiceNowError as exc:
        raise http_failure("change audit", exc) from None


def _collect(
    rows: list[dict[str, Any]],
    keep_ids: set[str],
    seen: set[str],
    found: list[str],
    *,
    require_new: bool,
) -> None:
    for row in rows:
        sys_id = str(row.get("sys_id") or "")
        correlation = str(row.get("correlation_id") or "")
        if len(sys_id) != 32 or sys_id in seen:
            continue
        if THREAD_ID.fullmatch(correlation) is None:
            continue
        if require_new and sys_id in keep_ids:
            continue
        seen.add(sys_id)
        found.append(sys_id)
