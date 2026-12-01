"""ServiceNow rows a decision may read. The fix catalog and signal tables stay in files.

Closed changes used by signal (c) come from the instance. The problem user
reads them. Empty correlation and the other project's marker are dropped.
The CI class is cmdb_ci.sys_class_name. The service is the relationship walk
the change repository's risk agent uses: parents, at most three hops. A
cmdb_ci_service reached by that walk is the service. Seeded service CIs are
not in that graph, so the service is then the catalog service of the CI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cm_agents.data.generate import SERVICES
from cm_agents.servicenow.client import ServiceNowError

from e2e.adapters.incident import ref, stamp
from e2e.data.fixtures import change_world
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
    "sys_created_by",
]
_DEPTH = 3
_OWNING_GROUP = {str(row["name"]): str(row["group"]) for row in SERVICES}
_CATALOG: dict[str, str] | None = None


@dataclass
class DecisionWorld:
    """Live rows shaped the way the signal table already reads them."""

    changes: list[dict[str, Any]] = field(default_factory=list)
    ci_index: dict[str, dict[str, str]] = field(default_factory=dict)
    id_to_name: dict[str, str] = field(default_factory=dict)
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
        relationships = client.get_records(
            "cmdb_rel_ci",
            query="parent.nameSTARTSWITHsyn-^ORchild.nameSTARTSWITHsyn-",
            fields=["parent", "child"],
            page_size=200,
            max_records=2000,
            display_value=True,
        )
        service_rows = client.get_table(
            "cmdb_ci_service",
            query="nameSTARTSWITHSYN",
            fields=["name"],
            limit=20,
        )
    except ServiceNowError as exc:
        raise http_failure("decision evidence", exc) from None
    if (
        len(ci_rows) >= 800
        or len(changes) >= 2000
        or len(relationships) >= 2000
        or len(service_rows) >= 20
    ):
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
    shaped: list[dict[str, Any]] = []
    for row in select_decision_rows(changes):
        name = id_to_name.get(ref(row.get("cmdb_ci")), "")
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
    parents = _parents(relationships)
    service_cis = {str(row.get("name") or "") for row in service_rows if row.get("name")}
    catalog = _catalog()
    index: dict[str, dict[str, str]] = {}
    for row in ci_rows:
        name = str(row.get("name") or "")
        if not name:
            continue
        schedule = schedule_names.get(ref(row.get("maintenance_schedule")), "")
        index[name] = {
            "ci_class": str(row.get("sys_class_name") or ""),
            "service": service_of(name, parents, catalog, service_cis),
            "schedule": schedule,
        }
    return DecisionWorld(
        changes=shaped,
        ci_index=index,
        id_to_name=id_to_name,
        schedule_names=schedule_names,
    )


def triage_index(client: Any) -> dict[str, dict[str, str]]:
    """CI class and owning group for triage. This does not read changes."""
    try:
        rows = client.get_records(
            "cmdb_ci",
            query="nameSTARTSWITHsyn-",
            fields=["name", "sys_class_name"],
            page_size=200,
            max_records=800,
        )
    except ServiceNowError as exc:
        raise http_failure("triage CI", exc) from None
    if len(rows) >= 800:
        raise WorldError("decision evidence exceeded the check")
    catalog = _catalog()
    index: dict[str, dict[str, str]] = {}
    for row in rows:
        name = str(row.get("name") or "")
        if not name:
            continue
        service = catalog.get(name, "")
        index[name] = {
            "ci_class": str(row.get("sys_class_name") or ""),
            "service": service,
            "group": _OWNING_GROUP.get(service, ""),
        }
    return index


def service_of(
    ci_name: str,
    parents_of: dict[str, list[str]],
    catalog: dict[str, str],
    service_cis: set[str],
) -> str:
    """Service of one CI.

    Relationships are parent-depends-on-child. Walking to parents moves
    toward the consumers. A cmdb_ci_service in that walk is the service.
    When the walk reaches none, the service is the catalog service of this CI.
    """
    seen = {ci_name}
    frontier = [ci_name]
    for _ in range(_DEPTH):
        nxt: list[str] = []
        for name in frontier:
            for parent in parents_of.get(name, []):
                if parent not in seen:
                    seen.add(parent)
                    nxt.append(parent)
        frontier = nxt
    found: list[str] = []
    for name in seen:
        if name in service_cis and name not in found:
            found.append(name)
    if len(found) == 1:
        return found[0]
    if found:
        return ""
    return catalog.get(ci_name, "")


def _parents(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for row in rows:
        parent = _label(row.get("parent"))
        child = _label(row.get("child"))
        if not parent or not child or parent == child:
            continue
        bucket = found.setdefault(child, [])
        if parent not in bucket:
            bucket.append(parent)
    return found


def _catalog() -> dict[str, str]:
    global _CATALOG
    if _CATALOG is None:
        _changes, index = change_world()
        _CATALOG = {name: str(info.get("service") or "") for name, info in index.items()}
    return _CATALOG


def _label(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("display_value") or value.get("value") or "")
    return str(value or "")
