"""Change authority. It re-reads ServiceNow and does not call a model.

The plan-quality result and the risk factors are the risk agent's work note.
That note is code, in the form ``[agent:risk] scored:`` followed by
``name points (evidence)`` factors. Four of four passed only when the note
contains ``plan_quality_failed_check`` with ``0 checklist items failed`` and
every factor name is present. A missing note or a missing factor is unreadable,
so the criterion holds.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from cm_agents.data.import_time import parse_utc
from cm_agents.enablement.guard import blocks_schedule
from cm_agents.enablement.windows import freeze_hit, lead_time_met
from cm_agents.servicenow.changes import conflicts_for
from cm_agents.servicenow.client import ServiceNowError

from e2e.adapters.incident import ref, stamp
from e2e.authority.limits import Ledger, rebuild, within_caps
from e2e.authority.policy import load_policy
from e2e.authority.reasons import (
    CRITERION_UNREADABLE,
    EMERGENCY_NOT_DELEGATED,
    HIGH_RISK_NOT_DELEGATED,
)
from e2e.authority.root_cause import mechanism_from_note
from e2e.data.catalog import entries
from e2e.data.world import PHRASES
from e2e.errors import WorldError
from e2e.evidence import DecisionWorld, decision_world
from e2e.instance import http_failure
from e2e.scenario_records import require_thread_id

PLAN_FIELDS = ("implementation_plan", "backout_plan", "test_plan")
_CHECK = re.compile(r"plan_quality_failed_check\s+\d+\s+\((\d+) checklist items failed\)")
_CLOCK = re.compile(r"simulated now (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
_FACTORS = (
    "service_criticality",
    "impacted_services",
    "similar_change_failure_rate_12m",
    "change_caused_incidents_90d",
    "deployment_method",
    "outside_maintenance_window",
    "friday_evening_start",
    "plan_quality_failed_check",
    "emergency",
)
_NAMES = (
    "linked_problem",
    "catalog_plans",
    "risk_impact",
    "plan_quality",
    "conflict_freeze_lead",
    "open_priority",
    "autonomy_limits",
    "kill_switch_breaker",
)


@dataclass(frozen=True)
class AuthorityDecision:
    outcome: str
    reason: str
    comment: str


def plans_result(stored: dict[str, Any], catalog_rows: list[dict[str, Any]]) -> str:
    """pass when the three plan fields equal one catalog entry. Anything else fails."""
    for row in catalog_rows:
        if all(str(stored.get(field) or "") == str(row.get(field) or "") for field in PLAN_FIELDS):
            return "pass"
    return "fail"


def problem_result(problem: dict[str, Any] | None, journal: str) -> str:
    """A missing problem, or a cause that was not confirmed, is not approved."""
    if not problem:
        return "fail"
    mechanism = mechanism_from_note(journal)
    if mechanism in PHRASES:
        return "pass"
    return "fail"


def checklist_result(lines: list[str]) -> str:
    """pass, fail, or unreadable from the risk agent's recorded note."""
    scored = [line for line in lines if "[agent:risk] scored:" in line]
    if len(scored) != 1:
        return "unreadable"
    text = scored[0]
    match = _CHECK.search(text)
    if match is None or any(name not in text for name in _FACTORS):
        return "unreadable"
    if int(match.group(1)) == 0:
        return "pass"
    return "fail"


def delegation_hold(change_type: str, risk: str) -> str:
    """A hold code when policy does not delegate this change. Empty means decide."""
    kind = change_type.strip().lower()
    if kind == "emergency":
        return EMERGENCY_NOT_DELEGATED
    if kind != "normal":
        return CRITERION_UNREADABLE
    values = load_policy()["risk_values"]
    if risk in {str(values["very_high"]), str(values["high"])}:
        return HIGH_RISK_NOT_DELEGATED
    if risk in {str(values["moderate"]), str(values["low"])}:
        return ""
    return CRITERION_UNREADABLE


def evaluate(
    client: Any,
    change_id: str,
    *,
    authority_user: str,
    unreadable: str = "",
) -> AuthorityDecision:
    """Read the change and decide. This does not write the approval row."""
    change = _change(client, change_id)
    require_thread_id(str(change.get("correlation_id") or ""))
    held = delegation_hold(str(change.get("type") or ""), str(change.get("risk") or ""))
    if held:
        return AuthorityDecision(outcome="hold", reason=held, comment=_comment("hold", ()))
    world = decision_world(client)
    journal = _notes(client, "change_request", change_id)
    problem, problem_notes = _problem(client, change_id)
    rows = (
        ("linked_problem", _linked(problem, problem_notes)),
        ("catalog_plans", plans_result(change, list(entries()))),
        ("risk_impact", _risk_impact(change)),
        ("plan_quality", "unreadable" if journal is None else checklist_result(journal)),
        ("conflict_freeze_lead", _window(client, change, journal, world, unreadable)),
        ("open_priority", "unreadable"),
        ("autonomy_limits", "unreadable"),
        ("kill_switch_breaker", "unreadable"),
    )
    ledger = _ledger(client, world, change, authority_user, journal)
    results = list(rows)
    results[5] = ("open_priority", _priority(ledger))
    results[6] = ("autonomy_limits", _caps(ledger, str(change.get("risk") or "")))
    results[7] = ("kill_switch_breaker", _switch(ledger))
    return _outcome(results)


def apply(client: Any, change_id: str, decision: AuthorityDecision, user_name: str) -> None:
    """Write approve or reject on the authority user's requested row. A hold writes nothing."""
    if decision.outcome == "hold":
        return
    if decision.outcome not in {"approve", "reject"}:
        raise WorldError("authority outcome was not approve, reject, or hold")
    state = "approved" if decision.outcome == "approve" else "rejected"
    user_id = _user_id(client, user_name)
    rows = _requested(client, change_id, user_id)
    if len(rows) != 1:
        raise WorldError("change has no requested approver")
    approver_id = str(rows[0].get("sys_id") or "")
    try:
        client.update_record(
            "sysapproval_approver",
            approver_id,
            {"state": state, "comments": decision.comment},
        )
    except ServiceNowError as exc:
        raise http_failure("approval", exc) from None


def _outcome(results: list[tuple[str, str]]) -> AuthorityDecision:
    if any(result == "unreadable" for _name, result in results):
        return AuthorityDecision(
            outcome="hold",
            reason=CRITERION_UNREADABLE,
            comment=_comment("hold", results),
        )
    failed = [name for name, result in results if result == "fail"]
    if failed:
        return AuthorityDecision(
            outcome="reject",
            reason=failed[0],
            comment=_comment("reject", results),
        )
    return AuthorityDecision(outcome="approve", reason="", comment=_comment("approve", results))


def _comment(outcome: str, results: tuple[tuple[str, str], ...] | list[tuple[str, str]]) -> str:
    lines = [f"{name}: {result}" for name, result in results]
    lines.append(f"outcome: {outcome}")
    return "\n".join(lines)


def _linked(problem: dict[str, Any] | None, notes: list[str] | None) -> str:
    if notes is None:
        return "unreadable"
    return problem_result(problem, "\n".join(notes))


def _risk_impact(change: dict[str, Any]) -> str:
    risk = str(change.get("risk") or "")
    impact = str(change.get("impact") or "")
    values = load_policy()["risk_values"]
    delegated = {str(values["moderate"]), str(values["low"])}
    if not risk or not impact:
        return "unreadable" if not risk or not impact else "fail"
    if risk not in delegated:
        return "fail"
    return "pass"


def _window(
    client: Any,
    change: dict[str, Any],
    journal: list[str] | None,
    world: DecisionWorld,
    unreadable: str,
) -> str:
    if unreadable == "conflicts" or journal is None:
        return "unreadable"
    change_id = str(change.get("sys_id") or "")
    try:
        conflicts, status = conflicts_for(client, change_id)
    except ServiceNowError:
        return "unreadable"
    if status != "ok":
        return "unreadable"
    kind = str(change.get("type") or "")
    if any(blocks_schedule(str(row.get("type") or ""), kind) for row in conflicts):
        return "fail"
    ci_name = world.id_to_name.get(ref(change.get("cmdb_ci")), "")
    service = str(world.ci_index.get(ci_name, {}).get("service") or "")
    start_text = stamp(change.get("start_date"))
    end_text = stamp(change.get("end_date"))
    clock = _clock(journal)
    if not service or not start_text or not end_text or not clock:
        return "unreadable"
    start = parse_utc(start_text)
    end = parse_utc(end_text)
    now = parse_utc(clock)
    frozen = freeze_hit(service, start, end, list(load_policy()["freezes"]))
    if frozen:
        return "fail"
    lead_key = _lead_key(kind, str(change.get("risk") or ""))
    days = int(load_policy()["lead_time_business_days"][lead_key])
    if not lead_time_met(now, start, days):
        return "fail"
    return "pass"


def _priority(ledger: Ledger | None) -> str:
    if ledger is None or not ledger.readable:
        return "unreadable"
    if ledger.open_priority:
        return "fail"
    return "pass"


def _caps(ledger: Ledger | None, risk: str) -> str:
    if ledger is None:
        return "unreadable"
    return within_caps(ledger, risk=risk)


def _switch(ledger: Ledger | None) -> str:
    if ledger is None or not ledger.readable:
        return "unreadable"
    if ledger.kill_switch or ledger.breaker_open:
        return "fail"
    return "pass"


def _ledger(
    client: Any,
    world: DecisionWorld,
    change: dict[str, Any],
    authority_user: str,
    journal: list[str] | None,
) -> Ledger | None:
    if journal is None:
        return None
    ci_name = world.id_to_name.get(ref(change.get("cmdb_ci")), "")
    service = str(world.ci_index.get(ci_name, {}).get("service") or "")
    clock = _clock(journal)
    if not ci_name or not service or not clock:
        return None
    try:
        return rebuild(
            client,
            world,
            ci_name=ci_name,
            service=service,
            now=parse_utc(clock),
            authority_user=authority_user,
            subject_id=str(change.get("sys_id") or ""),
        )
    except (ServiceNowError, WorldError):
        return None


def _lead_key(change_type: str, risk: str) -> str:
    values = load_policy()["risk_values"]
    if change_type.strip().lower() == "emergency":
        return "emergency"
    if risk == str(values["low"]):
        return "normal_low"
    if risk == str(values["moderate"]):
        return "normal_moderate"
    return "normal_high"


def _clock(lines: list[str]) -> str:
    for line in lines:
        match = _CLOCK.search(line)
        if match:
            return match.group(1)
    return ""


def _change(client: Any, change_id: str) -> dict[str, Any]:
    fields = [
        "sys_id",
        "number",
        "correlation_id",
        "type",
        "risk",
        "impact",
        "cmdb_ci",
        "start_date",
        "end_date",
        *PLAN_FIELDS,
    ]
    try:
        return client.get_record("change_request", change_id, fields=fields)
    except ServiceNowError as exc:
        raise http_failure("change read", exc) from None


def _problem(client: Any, change_id: str) -> tuple[dict[str, Any] | None, list[str] | None]:
    try:
        rows = client.get_table(
            "problem",
            query=f"rfc={change_id}",
            fields=["sys_id", "number", "correlation_id", "rfc"],
            limit=2,
        )
    except ServiceNowError:
        return None, None
    if len(rows) > 1:
        raise WorldError("more than one problem links this change")
    if not rows:
        return None, []
    notes = _notes(client, "problem", str(rows[0].get("sys_id") or ""))
    if notes is None:
        return rows[0], None
    return rows[0], notes


def _notes(client: Any, table: str, record_id: str) -> list[str] | None:
    try:
        rows = client.get_table(
            "sys_journal_field",
            query=f"name={table}^element=work_notes^element_id={record_id}",
            fields=["value"],
            limit=80,
        )
    except ServiceNowError:
        return None
    return [str(row.get("value") or "") for row in rows]


def _requested(client: Any, change_id: str, user_id: str) -> list[dict[str, Any]]:
    try:
        return client.get_table(
            "sysapproval_approver",
            query=f"sysapproval={change_id}^state=requested^approver={user_id}",
            fields=["sys_id", "state"],
            limit=5,
        )
    except ServiceNowError as exc:
        raise http_failure("approval", exc) from None


def _user_id(client: Any, user_name: str) -> str:
    try:
        rows = client.get_table(
            "sys_user",
            query=f"user_name={user_name}",
            fields=["sys_id"],
            limit=2,
        )
    except ServiceNowError as exc:
        raise http_failure("authority user", exc) from None
    if len(rows) != 1 or len(str(rows[0].get("sys_id") or "")) != 32:
        raise WorldError("authority user was not readable")
    return str(rows[0]["sys_id"])
