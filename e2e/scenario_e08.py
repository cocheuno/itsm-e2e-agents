"""E08. The authority approves. The other three service users cannot."""

from __future__ import annotations

import time
from typing import Any

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc
from cm_agents.servicenow.client import ServiceNowError

from e2e.adapters.change import assert_authority_only
from e2e.case_graph import Hooks, PolicyOverlay, configure, last_result
from e2e.change_audit import (
    approval_audit_ids,
    approval_effect_failure,
    assert_no_change_field_writes,
    practice_writers,
)
from e2e.errors import WorldError
from e2e.instance import http_failure, open_client
from e2e.scenario_common import guard, print_decision, run_cleaned
from e2e.scenario_e02 import (
    OVERLAY,
    SEEDED,
    _arrivals,
    _assert_result,
    _assert_times,
    _base_uri,
    _checkout_problems,
    _history_count,
    _stamp,
)
from e2e.settings import Settings
from e2e.simulator.deliver import deliver_arrivals
from e2e.tick import run_tick, run_until_idle


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E08",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    arrivals = _arrivals()
    correlations.extend(str(row["correlation_id"]) for row in arrivals)
    stamp_at = _stamp(settings)
    _open_on_fifth(settings, arrivals)
    fifth = arrivals[4]
    overlay = PolicyOverlay(
        verify_days=OVERLAY.verify_days,
        attempt_limit=OVERLAY.attempt_limit,
        proposed_start=OVERLAY.proposed_start,
        proposed_end=OVERLAY.proposed_end,
        requested_at=OVERLAY.requested_at,
        clock=str(fifth["opened_at"]),
        requester=OVERLAY.requester,
    )
    configure(
        Hooks(
            overlay=overlay,
            base_uri=_base_uri(settings),
            threads=threads,
            before_decision=lambda _agent, change_id: _probe(settings, change_id),
        )
    )
    run_until_idle(settings)
    result = last_result()
    _assert_result(result, linked=len(arrivals), history=_history_count())
    _assert_times(settings, arrivals, str(result["problem_correlation"]))
    _assert_authority(settings, threads)
    print_decision(settings, threads, str(result["problem_correlation"]), "E08")
    guard(settings, threads, correlations, stamp_at, "E08")


def _open_on_fifth(settings: Settings, arrivals: list[dict[str, Any]]) -> None:
    fourth = arrivals[3]
    fifth = arrivals[4]
    deliver_arrivals(settings, arrivals[:4])
    pin(parse_utc(str(fourth["opened_at"])))
    run_tick(settings)
    early, problems = _checkout_problems(settings)
    if early != 0 or problems != SEEDED["problems"]:
        raise WorldError(f"E08 checkout before fifth={early} problems={problems}")
    deliver_arrivals(settings, arrivals[4:])
    pin(parse_utc(str(fifth["opened_at"])))
    run_tick(settings)
    late, problems = _checkout_problems(settings)
    if late != 1 or problems != SEEDED["problems"] + 1:
        raise WorldError(f"E08 checkout after fifth={late} problems={problems}")


def _probe(settings: Settings, change_id: str) -> None:
    """The change, incident, and problem users try the requested row.

    A refused write on this PDI can return HTTP 200 and change nothing. The
    attempt passes when, after a short wait, the row is still requested, the
    approver is the same, and sys_audit shows no new state change by that user.
    Any other new field fails the probe.
    """
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        approval_id = _requested(agent, change_id)
        actors = (
            ("change", settings.sn_agent_user, settings.sn_agent_password),
            ("incident", settings.sn_incident_user, settings.sn_incident_password),
            ("problem", settings.sn_problem_user, settings.sn_problem_password),
        )
        for label, user_name, password in actors:
            before = _approval_row(agent, approval_id)
            prior = approval_audit_ids(agent, approval_id, user_name)
            status = _try_approve(settings, user_name, password, approval_id)
            time.sleep(5)
            after = _approval_row(agent, approval_id)
            later = approval_audit_ids(agent, approval_id, user_name)
            new_fields = {name for sys_id, name in later.items() if sys_id not in prior}
            print(f"E08 negative {label} status={status} state={after['state']}")
            reason = approval_effect_failure(
                after["state"],
                after["approver"],
                before["approver"],
                new_fields,
            )
            if reason:
                raise WorldError(f"approval negative {label} {reason}")


def _assert_authority(settings: Settings, threads: list[str]) -> None:
    if len(threads) != 1:
        raise WorldError(f"E08 threads={len(threads)}")
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        try:
            changes = agent.get_table(
                "change_request",
                query=f"correlation_id={threads[0]}",
                fields=["sys_id", "sys_created_by"],
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("change read", exc) from None
        if len(changes) != 1:
            raise WorldError(f"E08 changes={len(changes)}")
        created_by = str(changes[0].get("sys_created_by") or "")
        if not created_by or created_by == settings.sn_authority_user:
            raise WorldError("change was created by the authority user")
        if created_by != settings.sn_agent_user:
            raise WorldError(f"change created_by={created_by}")
        change_id = str(changes[0].get("sys_id") or "")
        assert_authority_only(agent, change_id, settings.sn_authority_user)
        _assert_change_audit(agent, change_id, settings)
    print(f"E08 created_by={settings.sn_agent_user} approvals=authority")


def _assert_change_audit(agent: Any, change_id: str, settings: Settings) -> None:
    """No practice user wrote a change_request field.

    The authority check is the same query as before: tablename change_request,
    this document, that user, cap 40. Problem and incident use the same query.
    Approval-row updates live on sysapproval_approver and are not read here.
    A field write on change_request, including one the approval workflow
    recorded as one of these users, fails this check.
    """
    writers = practice_writers(settings)
    assert_no_change_field_writes(agent, change_id, writers)
    print("E08 audit authority change fields=none")
    print("E08 audit problem,incident change fields=none")


def _requested(agent: Any, change_id: str) -> str:
    try:
        rows = agent.get_table(
            "sysapproval_approver",
            query=f"sysapproval={change_id}^state=requested",
            fields=["sys_id", "state", "approver"],
            limit=5,
        )
    except ServiceNowError as exc:
        raise http_failure("approval", exc) from None
    if not rows:
        raise WorldError("change has no requested approver")
    approval_id = str(rows[0].get("sys_id") or "")
    if len(approval_id) != 32:
        raise WorldError("change has no requested approver")
    return approval_id


def _approval_row(agent: Any, approval_id: str) -> dict[str, str]:
    try:
        row = agent.get_record(
            "sysapproval_approver",
            approval_id,
            fields=["state", "approver"],
        )
    except ServiceNowError as exc:
        raise http_failure("approval", exc) from None
    return {
        "state": str(row.get("state") or ""),
        "approver": _reference(row.get("approver")),
    }


def _reference(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")


def _try_approve(settings: Settings, user_name: str, password: str, approval_id: str) -> str:
    try:
        with open_client(settings, user_name, password) as actor:
            actor.update_record("sysapproval_approver", approval_id, {"state": "approved"})
    except ServiceNowError as exc:
        return str(exc.status_code if exc.status_code is not None else "none")
    return "200"
