"""A failed rollback holds the case and opens the breaker for that service.

This is not one of E01 through E12. The change graph does not raise
rollback_failed from the simulator: a verified deploy returns before
run_rollback, and fail_at carries one step, so a rollback step never fails
the deploy that would reach it. The live run on 2026-12-03 closed successful.
Do not run this module again.
"""

from __future__ import annotations

from dataclasses import replace

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc

from e2e.adapters.incident import stamp
from e2e.authority.reasons import BREAKER_OPEN, ROLLBACK_FAILED
from e2e.case_graph import PolicyOverlay, last_result, run_another
from e2e.errors import WorldError
from e2e.scenario_common import (
    approval_states,
    change_record,
    cluster_correlations,
    configure_case,
    emit_held_report,
    graph_mark,
    guard,
    print_decision,
    print_usage,
    run_cleaned,
    service_of,
    thursday_window,
)
from e2e.scenario_e02 import _base_uri, _stamp
from e2e.settings import Settings
from e2e.tick import run_tick

_CLOCK = "2026-10-20 16:00:00"
_START = "2026-10-23 00:00:00"
_END = "2026-10-23 02:00:00"


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "rollback",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    stamp_at = _stamp(settings)
    before = graph_mark()
    base = _base_uri(settings)
    pin(parse_utc(_CLOCK))
    overlay = PolicyOverlay(
        verify_days=14,
        attempt_limit=2,
        proposed_start=_START,
        proposed_end=_END,
        requested_at=_CLOCK,
        clock=_CLOCK,
        requester="SYN Service Desk",
        fail_env="PROD",
        fail_step="rollback",
    )
    configure_case(
        settings,
        threads,
        overlay,
        base,
        focus=cluster_correlations("C05"),
    )
    try:
        run_tick(settings)
    except WorldError as exc:
        if ROLLBACK_FAILED not in str(exc):
            raise
    else:
        raise WorldError("rollback did not hold")
    result = last_result()
    key = str(result.get("problem_correlation") or "")
    if len(threads) != 1:
        raise WorldError(f"rollback threads={len(threads)}")
    failed = change_record(settings, threads[0], ["sys_id", "start_date", "state"])
    moment = stamp(failed.get("start_date"))
    if not moment:
        raise WorldError("rollback change has no start")
    print_decision(
        settings,
        [threads[0]],
        key,
        "rollback",
        confirmed=True,
        hold_code=ROLLBACK_FAILED,
        rows_stay_requested=False,
    )
    service = service_of(settings, "syn-ful-inventory")
    if not service:
        raise WorldError("rollback service was empty")
    start, end = thursday_window(moment, service)
    overlay = replace(
        overlay,
        proposed_start=start,
        proposed_end=end,
        requested_at=moment,
        clock=moment,
        fail_env="",
        fail_step="",
        stop_before_deploy=True,
    )
    pin(parse_utc(moment))
    configure_case(settings, threads, overlay, base, focus=cluster_correlations("C05"))
    try:
        run_another(settings, 2)
    except WorldError as exc:
        if BREAKER_OPEN not in str(exc):
            raise
    else:
        raise WorldError("breaker did not open after the failed rollback")
    if len(threads) != 2:
        raise WorldError(f"rollback threads={len(threads)}")
    states = approval_states(
        settings,
        str(change_record(settings, threads[1], ["sys_id"]).get("sys_id") or ""),
    )
    if "approved" in states or "rejected" in states or "requested" not in states:
        raise WorldError(f"rollback breaker approvals={states}")
    print_decision(
        settings,
        [threads[1]],
        key,
        "rollback-breaker",
        confirmed=True,
        hold_code=BREAKER_OPEN,
        rows_stay_requested=True,
    )
    print(f"rollback hold={ROLLBACK_FAILED} breaker={BREAKER_OPEN}")
    emit_held_report()
    print_usage("rollback", before)
    guard(settings, threads, correlations, stamp_at, "rollback")
