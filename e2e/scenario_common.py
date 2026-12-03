"""Seed checks, cleanup, and ServiceNow read-back shared by the scenarios.

Nothing here decides a cause, an approval, or a go.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from cm_agents.clock import pin
from cm_agents.servicenow.client import ServiceNowError

from e2e.case_graph import clear_hooks
from e2e.counts import format_counts, snapshot
from e2e.errors import WorldError
from e2e.guard import assert_run_quiet, deployment_incident_ids
from e2e.instance import http_failure, open_client
from e2e.readback import (
    comment_gap,
    confirmation_gap,
    go_line,
    hold_decision_gap,
    hold_line_gap,
)
from e2e.settings import Settings
from e2e.simulator.registry import clear as clear_delivered


def run_cleaned(
    settings: Settings,
    threads: list[str],
    label: str,
    body: Callable[[list[str]], None],
) -> None:
    """Start from the seeded counts, run body, then audit and delete what body created.

    Cleanup reads sys_audit before the delete. E02 uses that same cleanup.
    A Phase 5 scenario uses this function so it gets the same assertion.
    """
    from e2e.scenario_e02 import _cleanup, _snapshot

    clear_hooks()
    clear_delivered()
    keep: dict[str, set[str]] | None = None
    correlations: list[str] = []
    caught: BaseException | None = None
    try:
        require_seeded(settings, label, "before")
        keep = _snapshot(settings)
        body(correlations)
    except BaseException as exc:
        caught = exc
    try:
        if keep is not None:
            _cleanup(settings, threads, keep, correlations)
            require_seeded(settings, label, "after")
    except BaseException as exc:
        if caught is None:
            caught = exc
        elif isinstance(exc, WorldError):
            print(f"scenario cleanup failed {exc}")
        else:
            print(f"scenario cleanup failed {type(exc).__name__}")
    finally:
        pin(None)
        clear_hooks()
        clear_delivered()
    if caught is not None:
        raise caught


def require_seeded(settings: Settings, label: str, when: str) -> None:
    from e2e.scenario_e02 import SEEDED

    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        counts = snapshot(admin)
    for key, value in SEEDED.items():
        if counts[key] != value:
            raise WorldError(f"seeded state required {when} {format_counts(counts)}")
    print(f"{label} {when} {format_counts(counts)}")


def cluster_correlations(cluster: str) -> frozenset[str]:
    from e2e.data.fixtures import build_incidents

    found = {
        str(row["correlation_id"])
        for row in build_incidents()
        if row["cluster"] == cluster
    }
    if not found:
        raise WorldError(f"cluster {cluster} has no correlations")
    return frozenset(found)


def guard(
    settings: Settings,
    threads: list[str],
    correlations: list[str],
    stamp: str,
    label: str,
) -> None:
    allowed: set[str] = set()
    if correlations:
        allowed.update(_arrival_ids(settings, correlations))
    with open_client(settings, settings.sn_incident_user, settings.sn_incident_password) as reader:
        allowed.update(deployment_incident_ids(reader, set(threads)))
        outside = assert_run_quiet(reader, stamp, allowed)
    print(f"{label} guard={outside}")


def print_decision(
    settings: Settings,
    threads: list[str],
    problem_key: str,
    label: str,
    *,
    confirmed: bool = True,
    hold_code: str = "",
    deployed: bool = False,
    rows_stay_requested: bool = False,
) -> None:
    """Fail unless ServiceNow has this scenario's decision evidence.

    Problem notes are read as the authority user. Approval comments and the go
    note are read as the change user. Neither read uses the admin user. The
    comments column and a problem-user journal query are not the evidence.
    """
    if problem_key:
        _assert_problem(settings, problem_key, label, confirmed=confirmed, hold_code=hold_code)
    _assert_changes(
        settings,
        threads,
        label,
        deployed=deployed,
        rows_stay_requested=rows_stay_requested,
    )


def problem_row(settings: Settings, key: str) -> dict[str, Any]:
    with open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as reader:
        try:
            rows = reader.get_table(
                "problem",
                query=f"correlation_id={key}",
                fields=["sys_id", "number", "state", "known_error"],
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("problem", exc) from None
    if len(rows) != 1:
        raise WorldError(f"problems for the case={len(rows)}")
    return rows[0]


def count_problems_on(settings: Settings, ci_name: str) -> int:
    from e2e.counts import PROBLEMS

    with open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as reader:
        try:
            cis = reader.get_table("cmdb_ci", query=f"name={ci_name}", fields=["sys_id"], limit=2)
        except ServiceNowError as exc:
            raise http_failure("ci", exc) from None
        if len(cis) != 1:
            raise WorldError(f"ci rows={len(cis)}")
        ci_id = str(cis[0].get("sys_id") or "")
        try:
            rows = reader.get_records(
                "problem",
                query=f"{PROBLEMS}^cmdb_ci={ci_id}",
                fields=["sys_id"],
                page_size=20,
                max_records=20,
            )
        except ServiceNowError as exc:
            raise http_failure("problems on ci", exc) from None
    return len(rows)


def _assert_problem(
    settings: Settings,
    key: str,
    label: str,
    *,
    confirmed: bool,
    hold_code: str,
) -> None:
    if not confirmed and not hold_code:
        raise WorldError(f"{label} hold code was empty")
    row = problem_row(settings, key)
    problem_id = str(row.get("sys_id") or "")
    print(
        f"{label} problem={row.get('number') or 'empty'} "
        f"state={row.get('state') or 'empty'} "
        f"known_error={row.get('known_error') or 'empty'}"
    )
    notes = _journal(
        settings,
        settings.sn_authority_user,
        settings.sn_authority_password,
        table="problem",
        element="work_notes",
        record_id=problem_id,
        action="problem notes",
    )
    author = settings.sn_problem_user
    if confirmed:
        matched = [text for who, text in notes if who == author and confirmation_gap(text) == ""]
        if not matched:
            raise WorldError(f"{label} confirmation was not readable")
        print(f"{label} note author={author}")
        print(f"{label} note:\n{matched[0]}")
    else:
        matched = [
            text
            for who, text in notes
            if who == author and hold_decision_gap(text, hold_code) == ""
        ]
        if not matched:
            raise WorldError(f"{label} decision hold was not readable")
        print(f"{label} note author={author}")
        print(f"{label} note:\n{matched[0]}")
    if confirmed and hold_code:
        holds = [
            text
            for who, text in notes
            if who == author and hold_line_gap(text, hold_code) == ""
        ]
        if not holds:
            raise WorldError(f"{label} hold {hold_code} was not on the problem")
        print(f"{label} hold author={author}")
        print(f"{label} hold:\n{holds[0]}")


def _assert_changes(
    settings: Settings,
    threads: list[str],
    label: str,
    *,
    deployed: bool,
    rows_stay_requested: bool,
) -> None:
    if not threads:
        if deployed or rows_stay_requested:
            raise WorldError(f"{label} change was not opened")
        print(f"{label} approvals=0")
        return
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        for thread_id in threads:
            _assert_one_change(
                settings,
                agent,
                thread_id,
                label,
                deployed=deployed,
                rows_stay_requested=rows_stay_requested,
            )


def _assert_one_change(
    settings: Settings,
    agent: Any,
    thread_id: str,
    label: str,
    *,
    deployed: bool,
    rows_stay_requested: bool,
) -> None:
    try:
        changes = agent.get_table(
            "change_request",
            query=f"correlation_id={thread_id}",
            fields=["sys_id", "type", "state", "close_code", "sys_created_by"],
            limit=2,
        )
    except ServiceNowError as exc:
        raise http_failure("change read", exc) from None
    if len(changes) != 1:
        if deployed or rows_stay_requested:
            raise WorldError(f"{label} changes={len(changes)}")
        print(f"{label} changes={len(changes)}")
        return
    change = changes[0]
    print(
        f"{label} type={change.get('type') or 'empty'} "
        f"state={change.get('state') or 'empty'} "
        f"close={change.get('close_code') or 'empty'} "
        f"created_by={change.get('sys_created_by') or 'empty'}"
    )
    change_id = str(change.get("sys_id") or "")
    try:
        rows = agent.get_table(
            "sysapproval_approver",
            query=f"sysapproval={change_id}",
            fields=["sys_id", "state", "approver", "sys_updated_by"],
            limit=40,
        )
    except ServiceNowError as exc:
        raise http_failure("approval rows", exc) from None
    if rows_stay_requested:
        states = [str(row.get("state") or "") for row in rows]
        decided = [state for state in states if state in {"approved", "rejected"}]
        if decided or "requested" not in states:
            raise WorldError(
                f"{label} approvals requested="
                f"{states.count('requested')} decided={len(decided)}"
            )
    if not rows:
        if deployed:
            _assert_go(agent, change_id, label)
        print(f"{label} approvals=0")
        return
    names = _user_names(agent, [_ref(row.get("approver")) for row in rows])
    for row in rows:
        name = names.get(_ref(row.get("approver"))) or str(row.get("sys_updated_by") or "")
        state = str(row.get("state") or "")
        print(f"{label} approval approver={name or 'empty'} state={state or 'empty'}")
        if state not in {"approved", "rejected"}:
            continue
        outcome = "approve" if state == "approved" else "reject"
        comment = _authority_comment(
            agent,
            str(row.get("sys_id") or ""),
            outcome,
            settings.sn_authority_user,
        )
        if not comment:
            raise WorldError(f"{label} approval comment was not readable")
        print(f"{label} approval comment:\n{comment}")
    if deployed:
        _assert_go(agent, change_id, label)


def _authority_comment(agent: Any, approval_id: str, outcome: str, authority_user: str) -> str:
    if len(approval_id) != 32:
        return ""
    try:
        rows = agent.get_table(
            "sys_journal_field",
            query=f"name=sysapproval_approver^element=comments^element_id={approval_id}",
            fields=["value", "sys_created_by"],
            limit=10,
        )
    except ServiceNowError as exc:
        raise http_failure("approval comment", exc) from None
    matched = [
        str(row.get("value") or "")
        for row in rows
        if str(row.get("sys_created_by") or "") == authority_user
        and comment_gap(str(row.get("value") or ""), outcome=outcome) == ""
    ]
    return matched[0] if matched else ""


def _assert_go(agent: Any, change_id: str, label: str) -> None:
    try:
        rows = agent.get_table(
            "sys_journal_field",
            query=f"name=change_request^element=work_notes^element_id={change_id}",
            fields=["value", "sys_created_by"],
            limit=80,
        )
    except ServiceNowError as exc:
        raise http_failure("go note", exc) from None
    found = ""
    for row in rows:
        line = go_line(str(row.get("value") or ""))
        if line:
            found = line
            break
    if not found:
        raise WorldError(f"{label} go decision was not readable")
    print(f"{label} go: {found}")


def _journal(
    settings: Settings,
    user: str,
    password: str,
    *,
    table: str,
    element: str,
    record_id: str,
    action: str,
) -> list[tuple[str, str]]:
    with open_client(settings, user, password) as reader:
        try:
            rows = reader.get_table(
                "sys_journal_field",
                query=f"name={table}^element={element}^element_id={record_id}",
                fields=["value", "sys_created_by"],
                limit=80,
            )
        except ServiceNowError as exc:
            raise http_failure(action, exc) from None
    return [
        (str(row.get("sys_created_by") or ""), str(row.get("value") or ""))
        for row in rows
    ]


def _user_names(client: Any, user_ids: list[str]) -> dict[str, str]:
    usable = sorted({item for item in user_ids if len(item) == 32})
    if not usable:
        return {}
    try:
        rows = client.get_table(
            "sys_user",
            query="sys_idIN" + ",".join(usable),
            fields=["sys_id", "user_name"],
            limit=len(usable),
        )
    except ServiceNowError as exc:
        raise http_failure("approval user", exc) from None
    return {
        str(row.get("sys_id") or ""): str(row.get("user_name") or "")
        for row in rows
        if row.get("sys_id")
    }


def _arrival_ids(settings: Settings, correlations: list[str]) -> set[str]:
    with open_client(settings, settings.sn_incident_user, settings.sn_incident_password) as reader:
        try:
            rows = reader.get_records(
                "incident",
                query="correlation_idIN" + ",".join(correlations),
                fields=["sys_id"],
                page_size=20,
                max_records=20,
            )
        except ServiceNowError as exc:
            raise http_failure("arrival ids", exc) from None
    return {str(row.get("sys_id") or "") for row in rows if row.get("sys_id")}


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")
