"""ServiceNow rows a decision may read. The fix catalog and signal tables stay in files.

Closed changes used by signal (c), and the CI class and service used by a
decision, come from the instance. Empty correlation and the other project's
marker are dropped. The service key is the assignment group stored on that
CI's changes. The class is cmdb_ci.sys_class_name.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cm_agents.servicenow.client import ServiceNowError

from e2e.adapters.incident import ref, stamp
from e2e.errors import WorldError
from e2e.instance import http_failure
from e2e.scope import select_decision_rows

_CHANGE_QUERY = (
    "correlation_idSTARTSWITHSYN-CHG-"
    "^ORcorrelation_idSTARTSWITHSYN-OPEN-"
    "^ORcorrelation_idSTARTSWITHSYN-REL-"
    "^ORcorrelation_idSTARTSWITHSYN-E2E-E2E-"
)
_CHANGE_FIELDS = [
    "sys_id",
    "number",
    "correlation_id",
    "cmdb_ci",
    "short_description",
    "state",
    "type",
    "risk",
    "impact",
    "close_code",
    "closed_at",
    "start_date",
    "end_date",
    "assignment_group",
    "sys_created_by",
]


@dataclass
class DecisionWorld:
    """Live rows shaped the way the signal table already reads them."""

    changes: list[dict[str, Any]] = field(default_factory=list)
    ci_index: dict[str, dict[str, str]] = field(default_factory=dict)
    id_to_name: dict[str, str] = field(default_factory=dict)
    group_names: dict[str, str] = field(default_factory=dict)
    schedule_names: dict[str, str] = field(default_factory=dict)


def decision_world(client: Any) -> DecisionWorld:
    """Read the closed-change list and the CI class/service index."""
    try:
        ci_rows = client.get_records(
            "cmdb_ci",
            query="nameSTARTSWITHsyn-",
            fields=["sys_id", "name", "sys_class_name", "maintenance_schedule"],
            page_size=200,
            max_records=800,
        )
        schedules = client.get_table(
            "cmn_schedule",
            query="nameSTARTSWITHSYN",
            fields=["sys_id", "name"],
            limit=20,
        )
        changes = client.get_records(
            "change_request",
            query=_CHANGE_QUERY,
            fields=_CHANGE_FIELDS,
            page_size=200,
            max_records=2000,
        )
    except ServiceNowError as exc:
        raise http_failure("decision evidence", exc) from None
    if len(ci_rows) >= 800 or len(changes) >= 2000:
        raise WorldError("decision evidence exceeded the check")
    schedule_names = {
        str(row.get("sys_id") or ""): str(row.get("name") or "")
        for row in schedules
        if row.get("sys_id")
    }
    id_to_name = {
        str(row.get("sys_id") or ""): str(row.get("name") or "")
        for row in ci_rows
        if row.get("sys_id") and row.get("name")
    }
    group_ids = sorted(
        {ref(row.get("assignment_group")) for row in changes if ref(row.get("assignment_group"))}
    )
    group_names = _groups(client, group_ids)
    grouped: dict[str, set[str]] = {}
    shaped: list[dict[str, Any]] = []
    allowed = select_decision_rows(changes)
    for row in allowed:
        ci_id = ref(row.get("cmdb_ci"))
        name = id_to_name.get(ci_id, "")
        group = group_names.get(ref(row.get("assignment_group")), "")
        if name and group:
            grouped.setdefault(name, set()).add(group)
        if str(row.get("state") or "") != "3":
            continue
        closed = stamp(row.get("closed_at"))
        if not name or not closed:
            continue
        shaped.append(
            {
                "key": str(row.get("correlation_id") or ""),
                "correlation_id": str(row.get("correlation_id") or ""),
                "cmdb_ci": name,
                "state": "3",
                "closed_at": closed,
                "short_description": str(row.get("short_description") or ""),
            }
        )
    index: dict[str, dict[str, str]] = {}
    for row in ci_rows:
        name = str(row.get("name") or "")
        if not name:
            continue
        groups = grouped.get(name, set())
        service = next(iter(groups)) if len(groups) == 1 else ""
        schedule = schedule_names.get(ref(row.get("maintenance_schedule")), "")
        index[name] = {
            "ci_class": str(row.get("sys_class_name") or ""),
            "service": service,
            "schedule": schedule,
        }
    return DecisionWorld(
        changes=shaped,
        ci_index=index,
        id_to_name=id_to_name,
        group_names=group_names,
        schedule_names=schedule_names,
    )


def _groups(client: Any, group_ids: list[str]) -> dict[str, str]:
    if not group_ids:
        return {}
    found: dict[str, str] = {}
    for offset in range(0, len(group_ids), 40):
        chunk = group_ids[offset : offset + 40]
        try:
            rows = client.get_table(
                "sys_user_group",
                query="sys_idIN" + ",".join(chunk),
                fields=["sys_id", "name"],
                limit=len(chunk),
            )
        except ServiceNowError as exc:
            raise http_failure("assignment group", exc) from None
        for row in rows:
            found[str(row.get("sys_id") or "")] = str(row.get("name") or "")
    return found
