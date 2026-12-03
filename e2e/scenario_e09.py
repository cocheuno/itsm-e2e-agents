"""E09. One unreadable criterion holds. The row stays requested."""

from __future__ import annotations

from cm_agents.servicenow.client import ServiceNowError

from e2e.authority.reasons import CRITERION_UNREADABLE
from e2e.case_graph import Hooks, PolicyOverlay, configure, last_result
from e2e.errors import WorldError
from e2e.instance import http_failure, open_client
from e2e.scenario_common import guard, print_decision, problem_row, run_cleaned
from e2e.scenario_e02 import OVERLAY, _arrivals, _base_uri, _stamp
from e2e.scenario_e08 import _open_on_fifth
from e2e.settings import Settings
from e2e.tick import run_until_idle


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E09",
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
        fault_injection="conflicts",
    )
    configure(
        Hooks(
            overlay=overlay,
            base_uri=_base_uri(settings),
            threads=threads,
        )
    )
    try:
        run_until_idle(settings)
    except WorldError as exc:
        if CRITERION_UNREADABLE not in str(exc):
            raise
    else:
        raise WorldError("E09 did not hold")
    result = last_result()
    key = str(result.get("problem_correlation") or "")
    row = problem_row(settings, key)
    if str(row.get("state") or "") == "107":
        raise WorldError("E09 closed the problem")
    _assert_still_requested(settings, threads)
    print_decision(
        settings,
        threads,
        key,
        "E09",
        hold_code=CRITERION_UNREADABLE,
        rows_stay_requested=True,
    )
    print(f"E09 hold={CRITERION_UNREADABLE}")
    guard(settings, threads, correlations, stamp_at, "E09")


def _assert_still_requested(settings: Settings, threads: list[str]) -> None:
    if len(threads) != 1:
        raise WorldError(f"E09 threads={len(threads)}")
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        try:
            changes = agent.get_table(
                "change_request",
                query=f"correlation_id={threads[0]}",
                fields=["sys_id"],
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("change read", exc) from None
        if len(changes) != 1:
            raise WorldError(f"E09 changes={len(changes)}")
        change_id = str(changes[0].get("sys_id") or "")
        try:
            rows = agent.get_table(
                "sysapproval_approver",
                query=f"sysapproval={change_id}",
                fields=["state"],
                limit=40,
            )
        except ServiceNowError as exc:
            raise http_failure("approval rows", exc) from None
    decided = [row for row in rows if str(row.get("state") or "") in {"approved", "rejected"}]
    requested = [row for row in rows if str(row.get("state") or "") == "requested"]
    if decided or not requested:
        raise WorldError(
            f"E09 approved={len([row for row in rows if str(row.get('state')) == 'approved'])} "
            f"rejected={len([row for row in rows if str(row.get('state')) == 'rejected'])} "
            f"requested={len(requested)}"
        )
