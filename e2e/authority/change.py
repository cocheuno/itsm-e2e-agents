"""Change authority. It re-reads ServiceNow and does not call a model.

The plan-quality result and the risk factors are the risk agent's work note.
That note is code, in the form ``[agent:risk] scored:`` followed by
``name points (evidence)`` factors. Four of four passed only when the note
contains ``plan_quality_failed_check`` with ``0 checklist items failed`` and
every factor name is present. A missing note or a missing factor is unreadable,
so the criterion holds.

A journal value counts only when ``sys_created_by`` is the user who was supposed
to write it. The confirmation must be the problem user. The risk note and the
simulated-now note must be the change user. The same text from anyone else is
ignored.

``fault_injection`` is set only from a scenario policy overlay. The only value
that changes a criterion is ``conflicts``, and it marks the conflict check
unreadable. That can only hold the case. It cannot turn a failure into a pass.

Criteria 1 to 6 are about the change. A failure rejects. Criteria 7 and 8
limit how much autonomy is allowed. A failure of either holds, and the
approval rows stay requested. Criterion 7 holds with ``autonomy_cap``.
Criterion 8 holds with ``kill_switch`` or ``breaker_open``. An unreadable
criterion still holds with ``criterion_unreadable``, ahead of a limit.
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
from e2e.authority.limits import Ledger, cap_clause, rebuild, within_caps
from e2e.authority.policy import load_policy
from e2e.authority.reasons import (
    AUTONOMY_CAP,
    BREAKER_OPEN,
    CRITERION_UNREADABLE,
    EMERGENCY_NOT_DELEGATED,
    HIGH_RISK_NOT_DELEGATED,
    KILL_SWITCH,
)
from e2e.authority.root_cause import accepted_confirmation
from e2e.data.catalog import for_mechanism_class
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
    detail: str = ""


def plans_result(stored: dict[str, Any], *, mechanism: str, ci_class: str) -> str:
    """pass only when the three plans equal an entry for this mechanism and CI class.

    An empty mechanism or class is unreadable. A readable pair that does not
    match that entry fails, including a plan copied from a different entry.
    Two catalog rows share one mechanism and class when the CI names differ.
    Either of those rows is the entry for that pair.
    """
    if not mechanism or not ci_class:
        return "unreadable"
    rows = for_mechanism_class(mechanism, ci_class)
    if not rows:
        return "fail"
    for row in rows:
        if all(str(stored.get(field) or "") == str(row.get(field) or "") for field in PLAN_FIELDS):
            return "pass"
    return "fail"


def problem_result(
    problem: dict[str, Any] | None,
    notes: list[tuple[str, str]],
    *,
    problem_user: str,
) -> str:
    """A missing problem, or a cause the problem user did not confirm, fails."""
    if not problem or not problem_user:
        return "fail"
    for author, text in notes:
        if author != problem_user:
            continue
        if accepted_confirmation(text):
            return "pass"
    return "fail"


def confirmed_mechanism(notes: list[tuple[str, str]] | None, problem_user: str) -> str:
    """The one mechanism the problem user confirmed. Empty when it is not unique."""
    if not notes or not problem_user:
        return ""
    found: list[str] = []
    for author, text in notes:
        if author != problem_user:
            continue
        mechanism = accepted_confirmation(text)
        if mechanism and mechanism not in found:
            found.append(mechanism)
    if len(found) == 1:
        return found[0]
    return ""


def forced_unreadable(fault_injection: str) -> bool:
    """True only for the conflict injection. No other value forces a pass."""
    return fault_injection == "conflicts"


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
    problem_user: str,
    change_user: str,
    fault_injection: str = "",
) -> AuthorityDecision:
    """Read the change and decide. This does not write the approval row.

    ``fault_injection`` comes from the scenario overlay. Only ``conflicts``
    is honored, and it makes the conflict criterion unreadable. A missing or
    unreadable criterion holds. The injection cannot approve.
    """
    change = _change(client, change_id)
    require_thread_id(str(change.get("correlation_id") or ""))
    change_type = str(change.get("type") or "")
    risk_value = str(change.get("risk") or "")
    held = delegation_hold(change_type, risk_value)
    if held:
        return AuthorityDecision(
            outcome="hold",
            reason=held,
            comment=_comment("hold", ()),
            detail=_delegation_detail(change_type, risk_value),
        )
    world = decision_world(client)
    journal = _notes(client, "change_request", change_id)
    problem, problem_notes = _problem(client, change_id)
    change_lines = _authored(journal, change_user)
    ci_name = world.id_to_name.get(ref(change.get("cmdb_ci")), "")
    ci_class = str(world.ci_index.get(ci_name, {}).get("ci_class") or "")
    mechanism = confirmed_mechanism(problem_notes, problem_user)
    rows = (
        ("linked_problem", _linked(problem, problem_notes, problem_user)),
        ("catalog_plans", plans_result(change, mechanism=mechanism, ci_class=ci_class)),
        ("risk_impact", _risk_impact(change)),
        ("plan_quality", "unreadable" if change_lines is None else checklist_result(change_lines)),
        (
            "conflict_freeze_lead",
            _window(client, change, change_lines, world, fault_injection),
        ),
        ("open_priority", "unreadable"),
        ("autonomy_limits", "unreadable"),
        ("kill_switch_breaker", "unreadable"),
    )
    ledger = _ledger(client, world, change, authority_user, change_lines)
    results = list(rows)
    risk = str(change.get("risk") or "")
    results[5] = ("open_priority", _priority(ledger))
    results[6] = ("autonomy_limits", _caps(ledger, risk))
    results[7] = ("kill_switch_breaker", _switch(ledger))
    limit_reason, detail = _limit_hold(ledger, risk)
    return _outcome(results, limit_reason=limit_reason, detail=detail)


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


_LIMIT_CRITERIA = {"autonomy_limits", "kill_switch_breaker"}
_LIMIT_HOLDS = {KILL_SWITCH, BREAKER_OPEN, AUTONOMY_CAP}


def _outcome(
    results: list[tuple[str, str]],
    *,
    limit_reason: str = "",
    detail: str = "",
) -> AuthorityDecision:
    """Hold on unreadable evidence, then on a limit, and reject a content failure.

    An unreadable criterion holds before a limit. A kill switch holds before
    an open breaker, and either holds before the autonomy cap. A failure of
    criteria 1 to 6 rejects only when criteria 7 and 8 passed.
    """
    if any(result == "unreadable" for _name, result in results):
        names = [name for name, result in results if result == "unreadable"]
        return AuthorityDecision(
            outcome="hold",
            reason=CRITERION_UNREADABLE,
            comment=_comment("hold", results),
            detail=criterion_detail(names),
        )
    if limit_reason in _LIMIT_HOLDS:
        kept = detail if limit_reason in {AUTONOMY_CAP, BREAKER_OPEN} else ""
        return AuthorityDecision(
            outcome="hold",
            reason=limit_reason,
            comment=_comment("hold", results),
            detail=kept,
        )
    failed = [
        name
        for name, result in results
        if result == "fail" and name not in _LIMIT_CRITERIA
    ]
    if failed:
        return AuthorityDecision(
            outcome="reject",
            reason=failed[0],
            comment=_comment("reject", results),
        )
    failed_limits = [
        name for name, result in results if result == "fail" and name in _LIMIT_CRITERIA
    ]
    if failed_limits:
        return AuthorityDecision(
            outcome="hold",
            reason=CRITERION_UNREADABLE,
            comment=_comment("hold", results),
            detail=criterion_detail(failed_limits),
        )
    return AuthorityDecision(outcome="approve", reason="", comment=_comment("approve", results))


def _limit_hold(ledger: Ledger | None, risk: str) -> tuple[str, str]:
    """The hold code for criteria 7 and 8, and the cap clause when that is the code."""
    if ledger is None or not ledger.readable:
        return "", ""
    if ledger.kill_switch:
        return KILL_SWITCH, ""
    if ledger.breaker_open:
        return BREAKER_OPEN, " ".join(ledger.breaker_evidence)
    clause = cap_clause(ledger, risk)
    if clause:
        return AUTONOMY_CAP, cap_detail(clause, ledger)
    return "", ""


def criterion_detail(names: list[str]) -> str:
    """The criteria a criterion_unreadable hold could not read."""
    if not names:
        return ""
    word = "Criterion" if len(names) == 1 else "Criteria"
    return f"{word} {', '.join(names)}."


def cap_detail(clause: str, ledger: Ledger) -> str:
    """The limit name, then the changes that limit counted.

    The clause stays first so a reader can still find it on the hold line.
    A limit that does not count changes keeps the clause alone.
    """
    if clause == "auto_approved_normal_per_service_per_7_days":
        names = ledger.seven_day_changes
    elif clause == "open_auto_approved_per_ci":
        names = ledger.open_ci_changes
    else:
        names = ()
    if not names:
        return clause
    return f"{clause}. Changes counted: {', '.join(names)}."


def _delegation_detail(change_type: str, risk: str) -> str:
    """Which fact was unreadable when delegation cannot name a criterion."""
    kind = change_type.strip().lower()
    if kind in {"emergency", "normal"}:
        values = load_policy()["risk_values"]
        known = {
            str(values["very_high"]),
            str(values["high"]),
            str(values["moderate"]),
            str(values["low"]),
        }
        if kind == "normal" and risk not in known:
            return "Criterion risk."
        return ""
    return "Criterion change type."


def _comment(outcome: str, results: tuple[tuple[str, str], ...] | list[tuple[str, str]]) -> str:
    lines = [f"{name}: {result}" for name, result in results]
    lines.append(f"outcome: {outcome}")
    return "\n".join(lines)


def _linked(
    problem: dict[str, Any] | None,
    notes: list[tuple[str, str]] | None,
    problem_user: str,
) -> str:
    if notes is None:
        return "unreadable"
    return problem_result(problem, notes, problem_user=problem_user)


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
    fault_injection: str,
) -> str:
    # The injection is applied before the conflict read. It cannot return pass.
    if forced_unreadable(fault_injection) or journal is None:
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


def _problem(
    client: Any, change_id: str
) -> tuple[dict[str, Any] | None, list[tuple[str, str]] | None]:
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


def _notes(client: Any, table: str, record_id: str) -> list[tuple[str, str]] | None:
    try:
        rows = client.get_table(
            "sys_journal_field",
            query=f"name={table}^element=work_notes^element_id={record_id}",
            fields=["value", "sys_created_by"],
            limit=80,
        )
    except ServiceNowError:
        return None
    return [(str(row.get("sys_created_by") or ""), str(row.get("value") or "")) for row in rows]


def _authored(notes: list[tuple[str, str]] | None, user: str) -> list[str] | None:
    """Work-note text written by ``user``. A failed read stays unreadable."""
    if notes is None:
        return None
    if not user:
        return []
    return [text for author, text in notes if author == user]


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
