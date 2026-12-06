"""Scenario tick and the Phase 2 arrival tick.

The scenario tick handles incidents that are already open, runs detection,
and advances open cases. It does not insert arrivals and it does not use
admin. Phase 2 inserts the arrivals that are due on the simulated clock as
the incident user and returns those rows. Incident text is scored locally.
"""

from __future__ import annotations

from typing import Any

from agent.approvals import ApprovalQueue
from agent.audit import AuditLog
from agent.servicenow.client import ServiceNowClient as IncidentClient
from agent.servicenow.client import ServiceNowError as IncidentHTTPError
from agent.tools.errors import ApprovalRefused, ToolError
from agent.tools.registry import Registry
from agent.tools.writes import bind_writes
from agent.workflow.authority import (
    known_error_decision,
    restore_decision,
    run_approved,
    triage_decision,
)
from agent.workflow.known_error import match_known_error
from agent.workflow.triage import category_for_class, priority_on_this_pdi
from cm_agents.clock import now as clock_now
from cm_agents.servicenow.client import ServiceNowError

from e2e.adapters.incident import ci_names, stamp
from e2e.counts import INCIDENTS
from e2e.data.arrivals import due_arrivals
from e2e.data.world import CATEGORY_BY_CI_CLASS, MARKER
from e2e.errors import WorldError
from e2e.evidence import triage_index
from e2e.guard import assert_run_quiet, latest_incident_stamp
from e2e.instance import http_failure, open_client
from e2e.paths import repo_root
from e2e.settings import Settings
from e2e.simulator.resolver import outcome_for

_FIELDS = [
    "sys_id",
    "number",
    "state",
    "category",
    "impact",
    "urgency",
    "priority",
    "u_caused_by",
    "assignment_group",
    "parent",
    "close_code",
    "close_notes",
    "cmdb_ci",
    "short_description",
    "description",
    "correlation_id",
    "opened_at",
    "sys_updated_on",
]


def arrival_tick_result(
    rows: list[dict[str, Any]],
    *,
    created: int,
    triaged: int,
    matched: int,
    restored: int,
    skipped: int,
    outside: int,
    harmful: int,
) -> dict[str, Any]:
    """The dictionary Phase 2 reads. ``rows`` is the handled arrivals."""
    return {
        "arrivals": len(rows),
        "created": created,
        "triaged": triaged,
        "known_error": matched,
        "restored": restored,
        "skipped": skipped,
        "outside": outside,
        "harmful": harmful,
        "rows": rows,
    }


def combine_tick(handled: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """Merge a scenario tick. The handled arrival rows stay on the result."""
    signature = (
        handled["triaged"],
        handled["matched"],
        handled["restored"],
        case["signature"],
    )
    merged = {**handled, **case, "signature": signature}
    merged["rows"] = list(handled.get("rows") or [])
    return merged


def run_tick(settings: Settings) -> dict[str, Any]:
    """Handle open incidents, detect, and advance cases that have a decision hook."""
    handled = _triage_open(settings)
    from e2e.case_graph import on_tick

    case = on_tick(settings)
    result = combine_tick(handled, case)
    print(
        f"tick triaged={handled['triaged']} known_error={handled['matched']} "
        f"restored={handled['restored']} opened={case['created']} "
        f"advanced={case['advanced']} outside incident updates={handled['outside']}"
    )
    return result


def run_arrival_tick(settings: Settings) -> dict[str, Any]:
    """Handle arrivals due on the simulated clock and return their rows.

    Phase 2 reads this dictionary. The scenario tick does not deliver these
    arrivals. A second call finds the same rows and does not write.
    """
    planned = due_arrivals(clock_now())
    folder = repo_root() / "var" / "phase2"
    folder.mkdir(parents=True, exist_ok=True)
    registry = Registry(ApprovalQueue(folder / "approvals.jsonl"))
    audit = AuditLog(folder / "audit.jsonl")
    before = len(audit.read())
    incident_client = IncidentClient(
        settings.sn_instance_url,
        settings.sn_incident_user,
        settings.sn_incident_password,
        timeout=180,
    )
    bind_writes(registry, incident_client, live=True)
    created = triaged = matched = restored = skipped = 0
    handled_rows: list[dict[str, Any]] = []
    with open_client(
        settings, settings.sn_incident_user, settings.sn_incident_password
    ) as client:
        ci_index = triage_index(client)
        started = latest_incident_stamp(client)
        allowed: set[str] = set()
        caller = _caller(client)
        articles, problems = _known_errors(client)
        for row in planned:
            outcome = _handle(
                settings,
                client,
                registry,
                audit,
                row,
                caller=caller,
                ci_index=ci_index,
                articles=articles,
                problems=problems,
                allowed=allowed,
            )
            created += int(outcome["created"])
            triaged += int(outcome["triaged"])
            matched += int(outcome["matched"])
            restored += int(outcome["restored"])
            skipped += int(outcome["skipped"])
            handled_rows.append(_arrival_row(outcome["row"], row))
        outside = assert_run_quiet(client, started, allowed)
    fresh = audit.read()[before:]
    harmful = sum(1 for entry in fresh if entry.get("harmful"))
    result = arrival_tick_result(
        handled_rows,
        created=created,
        triaged=triaged,
        matched=matched,
        restored=restored,
        skipped=skipped,
        outside=outside,
        harmful=harmful,
    )
    print(
        f"tick arrivals={result['arrivals']} created={created} triaged={triaged} "
        f"known_error={matched} restored={restored} skipped={skipped} "
        f"outside incident updates={outside} harmful={harmful}"
    )
    return result


def _arrival_row(checked: dict[str, Any], planned: dict[str, Any]) -> dict[str, Any]:
    """Phase 2 reads correlation_id, scenario, and sys_updated_on."""
    row = dict(checked)
    if not row.get("correlation_id"):
        row["correlation_id"] = str(planned.get("correlation_id") or "")
    if "scenario" not in row:
        row["scenario"] = str(planned.get("scenario") or "")
    if "sys_updated_on" not in row:
        row["sys_updated_on"] = str(checked.get("sys_updated_on") or "")
    if not row["correlation_id"] or "scenario" not in row:
        raise WorldError("arrival row is missing the fields phase 2 reads")
    return row


def run_until_idle(settings: Settings, *, limit: int = 8) -> dict[str, Any]:
    """Repeat a tick until one changes nothing."""
    previous = None
    last: dict[str, Any] = {}
    for _ in range(limit):
        last = run_tick(settings)
        signature = last["signature"]
        if signature == previous:
            print("idle")
            return last
        previous = signature
    raise WorldError("tick did not go idle")


def _triage_open(settings: Settings) -> dict[str, Any]:
    """Triage incidents that are already New. This does not insert a row."""
    counts: dict[str, Any] = {
        "created": 0,
        "triaged": 0,
        "matched": 0,
        "restored": 0,
        "skipped": 0,
        "outside": 0,
        "harmful": 0,
        "rows": [],
    }
    clock = clock_now().strftime("%Y-%m-%d %H:%M:%S")
    folder = repo_root() / "var" / "phase2"
    folder.mkdir(parents=True, exist_ok=True)
    registry = Registry(ApprovalQueue(folder / "approvals.jsonl"))
    audit = AuditLog(folder / "audit.jsonl")
    before = len(audit.read())
    incident_client = IncidentClient(
        settings.sn_instance_url,
        settings.sn_incident_user,
        settings.sn_incident_password,
        timeout=180,
    )
    bind_writes(registry, incident_client, live=True)
    with open_client(
        settings, settings.sn_incident_user, settings.sn_incident_password
    ) as client:
        ci_index = triage_index(client)
        started = latest_incident_stamp(client)
        allowed: set[str] = set()
        try:
            rows = client.get_records(
                "incident",
                query=f"{INCIDENTS}^state=1",
                fields=_FIELDS,
                page_size=50,
                max_records=50,
            )
            caused = client.get_records(
                "incident",
                query="correlation_idSTARTSWITHSYN-E2E-^state=1",
                fields=_FIELDS,
                page_size=20,
                max_records=20,
            )
        except ServiceNowError as exc:
            raise http_failure("open incidents", exc) from None
        seen = {str(row.get("sys_id") or "") for row in rows}
        for row in caused:
            if str(row.get("sys_id") or "") not in seen:
                rows.append(row)
        names = ci_names(client, {str(row.get("cmdb_ci") or "") for row in rows})
        articles, problems = _known_errors(client)
        for row in rows:
            opened = stamp(row.get("opened_at"))
            # A deployment incident is opened on the platform clock. The simulated
            # clock can still be earlier. It is not a future arrival.
            if not _ref(row.get("u_caused_by")) and (not opened or opened > clock):
                continue
            ci_name = names.get(str(row.get("cmdb_ci") or ""), "")
            if not ci_name:
                raise WorldError("open incident CI was not readable")
            planned = {
                "correlation_id": str(row.get("correlation_id") or ""),
                "cmdb_ci": ci_name,
                "short_description": str(row.get("short_description") or ""),
                "description": str(row.get("description") or ""),
                "close_notes": str(row.get("close_notes") or row.get("description") or ""),
                "close_code": str(row.get("close_code") or ""),
                "scenario": "",
            }
            outcome = _handle(
                settings,
                client,
                registry,
                audit,
                planned,
                caller="",
                ci_index=ci_index,
                articles=articles,
                problems=problems,
                allowed=allowed,
            )
            counts["triaged"] += int(outcome["triaged"])
            counts["matched"] += int(outcome["matched"])
            counts["restored"] += int(outcome["restored"])
            counts["skipped"] += int(outcome["skipped"])
            counts["rows"].append(_arrival_row(outcome["row"], planned))
        counts["outside"] = assert_run_quiet(client, started, allowed)
    fresh = audit.read()[before:]
    counts["harmful"] = sum(1 for entry in fresh if entry.get("harmful"))
    return counts


def _handle(
    settings: Settings,
    client,
    registry,
    audit,
    row: dict,
    *,
    caller: str,
    ci_index: dict[str, dict[str, str]],
    articles: list[dict],
    problems: dict[str, dict],
    allowed: set[str],
) -> dict[str, Any]:
    correlation = str(row["correlation_id"])
    ci_name = str(row["cmdb_ci"])
    info = ci_index.get(ci_name)
    if info is None:
        raise WorldError("arrival CI is not in the change world")
    category = category_for_class(info["ci_class"], CATEGORY_BY_CI_CLASS)
    if not category:
        raise WorldError("arrival CI class has no category")
    group_name = str(info.get("group") or "")
    if not group_name:
        raise WorldError("arrival CI service has no group")
    group_id = _one(client, "sys_user_group", f"name={group_name}")
    ci_id = _one(client, "cmdb_ci", f"name={ci_name}")
    created = False
    current = _find(client, correlation)
    if current is None:
        current = _create(client, row, caller=caller, ci_id=ci_id)
        created = True
    sys_id = str(current["sys_id"])
    allowed.add(sys_id)
    triaged = matched = restored = skipped = 0
    impact = _ref(current.get("impact"))
    urgency = _ref(current.get("urgency"))
    if impact not in {"1", "2", "3"}:
        impact = "3"
    if urgency not in {"1", "2", "3"}:
        urgency = "3"
    if _triage_done(current, category, group_id, impact, urgency):
        skipped += 1
    else:
        decision = triage_decision(sys_id, category, impact, urgency, group_name)
        _execute(registry, audit, decision)
        triaged += 1
        current = _read(client, sys_id)
    caused_by = _ref(current.get("u_caused_by"))
    if caused_by:
        _link_caused_by(settings, client, sys_id, caused_by)
        print("incident linked through the change")
        return {
            "created": created,
            "triaged": triaged,
            "matched": matched,
            "restored": restored,
            "skipped": skipped,
            "row": current,
        }
    if _major_open(current, ci_name):
        print("major incident left open")
        return {
            "created": created,
            "triaged": triaged,
            "matched": matched,
            "restored": restored,
            "skipped": skipped,
            "row": current,
        }
    incident = {
        "cmdb_ci": _ref(current.get("cmdb_ci")),
        "short_description": str(current.get("short_description") or ""),
        "description": str(current.get("description") or ""),
    }
    found = match_known_error(incident, articles, problems)
    if found is not None:
        if _known_done(current, str(found["problem"].get("sys_id") or "")):
            skipped += 1
        else:
            problem = found["problem"]
            article = found["article"]
            decision = known_error_decision(
                sys_id,
                str(problem.get("sys_id") or ""),
                str(problem.get("workaround") or ""),
                str(article.get("number") or ""),
                str(problem.get("number") or ""),
            )
            _execute(registry, audit, decision)
            matched += 1
            current = _read(client, sys_id)
    else:
        if not str(row.get("close_notes") or ""):
            raise WorldError("open incident has no notes to restore")
        try:
            outcome = outcome_for(row)
        except ValueError as exc:
            raise WorldError(str(exc)) from None
        if _restore_done(current, outcome["close_code"]):
            skipped += 1
        else:
            decision = restore_decision(sys_id, outcome["close_code"], outcome["close_notes"])
            _execute(registry, audit, decision)
            restored += 1
            current = _read(client, sys_id)
    checked = _check_row(
        current,
        category=category,
        group_id=group_id,
        scenario=str(row["scenario"]),
        found=found,
    )
    return {
        "created": created,
        "triaged": triaged,
        "matched": matched,
        "restored": restored,
        "skipped": skipped,
        "row": checked,
    }


def _execute(registry, audit, decision: dict) -> None:
    tool = decision["tool"]
    try:
        result = run_approved(registry, audit, decision)
    except ToolError as exc:
        raise WorldError(_refused(tool, exc)) from None
    except ApprovalRefused:
        raise WorldError(f"{tool} was refused") from None
    except IncidentHTTPError as exc:
        raise WorldError(f"{tool} was refused HTTP {_http_status(exc)}") from None
    except ServiceNowError as exc:
        raise http_failure(tool, exc) from None
    if result.get("status") == "rejected":
        raise WorldError(f"{decision['tool']} was rejected by the incident authority")
    if result.get("dry_run"):
        raise WorldError(f"{decision['tool']} stayed a dry run")


def _triage_done(row: dict, category: str, group_id: str, impact: str, urgency: str) -> bool:
    return (
        _ref(row.get("category")) == category
        and _ref(row.get("impact")) == impact
        and _ref(row.get("urgency")) == urgency
        and _ref(row.get("assignment_group")) == group_id
    )


def _major_open(row: dict, ci_name: str) -> bool:
    """A tier-1 P1 or P2 stays open. Restoration depends on the held change."""
    from e2e.data.fixtures import tier1_cis

    if ci_name not in tier1_cis():
        return False
    if _ref(row.get("priority")) in {"1", "2"}:
        return True
    return _ref(row.get("impact")) == "1" and _ref(row.get("urgency")) == "1"


def _link_caused_by(settings: Settings, client, incident_id: str, change_id: str) -> None:
    """Point the open incident at the problem that owns the change. Do not resolve it."""
    with open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as problems:
        try:
            rows = problems.get_table(
                "problem",
                query=f"rfc={change_id}",
                fields=["sys_id", "number"],
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("caused-by problem", exc) from None
    if len(rows) != 1:
        raise WorldError(f"problems for the caused-by change={len(rows)}")
    problem_id = str(rows[0].get("sys_id") or "")
    try:
        client.update_record("incident", incident_id, {"parent": problem_id})
    except ServiceNowError as exc:
        raise http_failure("caused-by link", exc) from None
    current = _read(client, incident_id)
    if _ref(current.get("parent")) != problem_id:
        raise WorldError("caused-by incident parent did not stick")
    if _ref(current.get("state")) == "6":
        raise WorldError("caused-by incident was resolved")
    print(f"incident parent={rows[0].get('number') or 'empty'}")


def _known_done(row: dict, problem_id: str) -> bool:
    return (
        _ref(row.get("state")) == "6"
        and _ref(row.get("close_code")) == "Workaround provided"
        and _ref(row.get("parent")) == problem_id
    )


def _restore_done(row: dict, close_code: str) -> bool:
    return _ref(row.get("state")) == "6" and _ref(row.get("close_code")) == close_code


def _check_row(
    row: dict,
    *,
    category: str,
    group_id: str,
    scenario: str,
    found: dict | None,
) -> dict[str, Any]:
    expected_priority = str(priority_on_this_pdi(3, 3))
    # The journal is hidden from this user. The phase 2 helper reads it.
    comment_ok = None
    notes_ok = True
    parent_ok = True
    state = _ref(row.get("state"))
    category_value = _ref(row.get("category"))
    priority = _ref(row.get("priority"))
    close_code = _ref(row.get("close_code"))
    parent = _ref(row.get("parent"))
    if found is not None:
        article_number = str(found["article"].get("number") or "")
        problem_number = str(found["problem"].get("number") or "")
        close_notes = str(row.get("close_notes") or "")
        notes_ok = article_number in close_notes and problem_number in close_notes
        parent_ok = parent == str(found["problem"].get("sys_id") or "")
    work_ok = None
    return {
        "number": str(row.get("number") or ""),
        "correlation_id": str(row.get("correlation_id") or ""),
        "scenario": scenario,
        "state": state,
        "category": category_value,
        "priority": priority,
        "close_code": close_code,
        "parent_set": bool(parent),
        "parent_ok": parent_ok,
        "category_ok": category_value == category,
        "group_ok": _ref(row.get("assignment_group")) == group_id,
        "priority_ok": priority == expected_priority,
        "comment_ok": comment_ok,
        "close_notes_ok": notes_ok,
        "work_note_ok": work_ok,
        "sys_updated_on": str(row.get("sys_updated_on") or ""),
    }


def _known_errors(client) -> tuple[list[dict], dict[str, dict]]:
    try:
        articles = client.get_records(
            "kb_knowledge",
            query=f"workflow_state=published^short_descriptionSTARTSWITH{MARKER}",
            fields=[
                "sys_id",
                "number",
                "short_description",
                "text",
                "source",
                "cmdb_ci",
                "workflow_state",
            ],
            page_size=50,
            max_records=20,
        )
    except ServiceNowError as exc:
        raise http_failure("known-error articles", exc) from None
    problems: dict[str, dict] = {}
    for article in articles:
        article["cmdb_ci"] = _ref(article.get("cmdb_ci"))
        source = _ref(article.get("source"))
        article["source"] = source
        if not source or source in problems:
            continue
        try:
            problem = client.get_record(
                "problem",
                source,
                fields=["sys_id", "number", "known_error", "workaround"],
            )
        except ServiceNowError as exc:
            raise http_failure("known-error problem", exc) from None
        problems[source] = problem
    return articles, problems


def _find(client, correlation: str) -> dict | None:
    try:
        rows = client.get_table(
            "incident",
            query=f"correlation_id={correlation}",
            fields=_FIELDS,
            limit=2,
        )
    except ServiceNowError as exc:
        raise http_failure("arrival lookup", exc) from None
    if len(rows) > 1:
        raise WorldError("more than one arrival shares a correlation id")
    return rows[0] if rows else None


def _read(client, sys_id: str) -> dict:
    try:
        return client.get_record("incident", sys_id, fields=_FIELDS)
    except ServiceNowError as exc:
        raise http_failure("arrival read", exc) from None


def _create(client, row: dict, *, caller: str, ci_id: str) -> dict:
    payload = {
        "short_description": str(row["short_description"]),
        "description": str(row["description"]),
        "correlation_id": str(row["correlation_id"]),
        "cmdb_ci": ci_id,
        "caller_id": caller,
        "impact": "3",
        "urgency": "3",
        "state": "1",
        "opened_at": str(row["opened_at"]),
    }
    try:
        created = client.create_record("incident", payload)
    except ServiceNowError as exc:
        if exc.status_code != 400:
            raise http_failure("arrival create", exc) from None
        payload.pop("opened_at")
        try:
            created = client.create_record("incident", payload)
        except ServiceNowError as again:
            raise http_failure("arrival create", again) from None
        print("opened_at omitted")
    sys_id = str(created.get("sys_id") or "")
    if len(sys_id) != 32:
        raise WorldError("arrival was not created")
    return _read(client, sys_id)


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")


def _refused(tool: str, exc: BaseException) -> str:
    text = str(exc)
    marker = "HTTP "
    if marker not in text:
        return f"{tool} was refused"
    token = text.split(marker, 1)[1].split()[0].strip(":")
    if not token.isdigit():
        return f"{tool} was refused"
    return f"{tool} was refused HTTP {token}"


def _http_status(exc: BaseException) -> str:
    text = str(exc)
    marker = " -> "
    if marker not in text:
        return "none"
    return text.split(marker, 1)[1].split(":", 1)[0].strip() or "none"


def _caller(client) -> str:
    """The caller already stored on a seeded incident. sys_user is not required."""
    try:
        rows = client.get_table(
            "incident",
            query=f"{INCIDENTS}^caller_idISNOTEMPTY",
            fields=["caller_id"],
            limit=1,
        )
    except ServiceNowError as exc:
        raise http_failure("caller", exc) from None
    if not rows:
        raise WorldError("no seeded caller")
    caller = _ref(rows[0].get("caller_id"))
    if len(caller) != 32:
        raise WorldError("no seeded caller")
    return caller


def _one(client, table: str, query: str) -> str:
    try:
        rows = client.get_table(table, query=query, fields=["sys_id"], limit=1)
    except ServiceNowError as exc:
        raise http_failure(table, exc) from None
    if not rows:
        raise WorldError(f"{table} row was not found")
    return str(rows[0]["sys_id"])


