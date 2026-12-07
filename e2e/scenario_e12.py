"""E12. The cap, one open change per CI, and the breaker, all from policy.yaml.

The ledger is rebuilt from ServiceNow. This module does not count for itself.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc

from e2e.adapters.incident import stamp
from e2e.authority.reasons import AUTONOMY_CAP, BREAKER_OPEN
from e2e.case_graph import PolicyOverlay, last_result, run_another
from e2e.data.fixtures import tier1_cis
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
    problem_notes,
    run_cleaned,
    service_of,
    thursday_window,
)
from e2e.scenario_e02 import _base_uri, _stamp
from e2e.settings import Settings
from e2e.tick import run_tick, run_until_idle

_HR = ("syn-hr-benefits", "syn-hr-payroll", "syn-hr-recruiting")
_FULFILLMENT = "syn-ful-inventory"
_T0 = "2026-10-19 16:00:00"
_WINDOW_A = ("2026-10-23 00:00:00", "2026-10-23 02:00:00")
_DEPLOY_CLOCK = "2026-10-20 16:00:00"
_OPEN_CI = "open_auto_approved_per_ci"
_SEVEN_DAYS = "auto_approved_normal_per_service_per_7_days"


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E12",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    stamp_at = _stamp(settings)
    before = graph_mark()
    hr, fulfillment = _services(settings)
    base = _base_uri(settings)
    overlay = _overlay(_T0, _WINDOW_A[0], _WINDOW_A[1])
    before = _approve(settings, threads, overlay, base, "C12a", "E12-cap-1", before)
    start1 = _approved_start(settings, threads[0])
    if parse_utc(start1) <= parse_utc(_T0):
        raise WorldError(f"E12 first start is not in the future {start1}")
    _hold_same_ci(settings, threads, overlay, base)
    before = print_usage("E12-open-ci", before)
    second_clock = start1
    second_start, second_end = _plus_window(start1, days=7)
    overlay = _overlay(second_clock, second_start, second_end)
    before = _approve(settings, threads, overlay, base, "C12b", "E12-cap-2", before)
    start2 = _approved_start(settings, threads[-1])
    later = _within_seven_days(start1, start2)
    third_start, third_end = thursday_window(later, hr)
    overlay = _overlay(later, third_start, third_end)
    _hold_cap(settings, threads, overlay, base, "C12c", _SEVEN_DAYS)
    before = print_usage("E12-cap-3", before)
    _deploy_failed(settings, threads, base)
    before = print_usage("E12-breaker-close", before)
    closed = _closed_at(settings, threads[-1])
    _hold_breaker(settings, threads, base, fulfillment, closed)
    before = print_usage("E12-breaker-hold", before)
    emit_held_report()
    _approve_after_breaker(settings, threads, base, fulfillment, closed)
    print_usage("E12-breaker-clear", before)
    guard(settings, threads, correlations, stamp_at, "E12")


def _services(settings: Settings) -> tuple[str, str]:
    names = [service_of(settings, ci) for ci in _HR]
    if len(set(names)) != 1 or not names[0]:
        raise WorldError(f"E12 services={names}")
    if any(ci in tier1_cis() for ci in _HR):
        raise WorldError("E12 HR CI is tier-1")
    fulfillment = service_of(settings, _FULFILLMENT)
    if not fulfillment or fulfillment == names[0] or _FULFILLMENT in tier1_cis():
        raise WorldError(f"E12 fulfillment service={fulfillment or 'empty'}")
    print(f"E12 hr_service={names[0]} fulfillment_service={fulfillment}")
    return names[0], fulfillment


def _overlay(moment: str, start: str, end: str) -> PolicyOverlay:
    return PolicyOverlay(
        verify_days=14,
        attempt_limit=2,
        proposed_start=start,
        proposed_end=end,
        requested_at=moment,
        clock=moment,
        requester="SYN Service Desk",
        stop_before_deploy=True,
    )


def _approve(
    settings: Settings,
    threads: list[str],
    overlay: PolicyOverlay,
    base: str,
    cluster: str,
    label: str,
    before: dict[str, int],
) -> dict[str, int]:
    pin(parse_utc(overlay.clock))
    configure_case(
        settings,
        threads,
        overlay,
        base,
        focus=cluster_correlations(cluster),
    )
    run_until_idle(settings)
    if not threads:
        raise WorldError(f"{label} opened no change")
    _require_scheduled(settings, threads[-1], label)
    result = last_result()
    print_decision(
        settings,
        [threads[-1]],
        str(result.get("problem_correlation") or ""),
        label,
    )
    return print_usage(label, before)


def _hold_same_ci(
    settings: Settings,
    threads: list[str],
    overlay: PolicyOverlay,
    base: str,
) -> None:
    """The first change is still in the future, so only the open-CI cap applies."""
    pin(parse_utc(_T0))
    configure_case(
        settings,
        threads,
        overlay,
        base,
        focus=cluster_correlations("C12a"),
    )
    _expect("E12-open-ci", lambda: run_another(settings, 2), AUTONOMY_CAP)
    _require_clause(settings, _OPEN_CI)
    _require_requested(settings, threads[-1], "E12-open-ci")
    print_decision(
        settings,
        [threads[-1]],
        str(last_result().get("problem_correlation") or ""),
        "E12-open-ci",
        confirmed=True,
        hold_code=AUTONOMY_CAP,
        rows_stay_requested=True,
    )


def _hold_cap(
    settings: Settings,
    threads: list[str],
    overlay: PolicyOverlay,
    base: str,
    cluster: str,
    clause: str,
) -> None:
    pin(parse_utc(overlay.clock))
    configure_case(
        settings,
        threads,
        overlay,
        base,
        focus=cluster_correlations(cluster),
    )
    _expect(f"E12-{clause}", lambda: run_tick(settings), AUTONOMY_CAP)
    _require_clause(settings, clause)
    _require_requested(settings, threads[-1], "E12-cap-3")
    print_decision(
        settings,
        [threads[-1]],
        str(last_result().get("problem_correlation") or ""),
        "E12-cap-3",
        confirmed=True,
        hold_code=AUTONOMY_CAP,
        rows_stay_requested=True,
    )


def _deploy_failed(settings: Settings, threads: list[str], base: str) -> None:
    pin(parse_utc(_DEPLOY_CLOCK))
    configure_case(
        settings,
        threads,
        replace(
            _overlay(_DEPLOY_CLOCK, _WINDOW_A[0], _WINDOW_A[1]),
            stop_before_deploy=False,
            fail_env="PROD",
            fail_step="first",
        ),
        base,
        focus=cluster_correlations("C05"),
    )
    run_tick(settings)
    change = change_record(settings, threads[-1], ["sys_id", "state", "close_code"])
    state = str(change.get("state") or "")
    close_code = str(change.get("close_code") or "")
    if state != "3" or close_code != "unsuccessful":
        raise WorldError(f"E12 close={state or 'empty'}/{close_code or 'empty'}")
    print_decision(
        settings,
        [threads[-1]],
        str(last_result().get("problem_correlation") or ""),
        "E12-breaker-close",
        deployed=True,
    )


def _hold_breaker(
    settings: Settings,
    threads: list[str],
    base: str,
    service: str,
    closed: str,
) -> None:
    start, end = thursday_window(closed, service)
    pin(parse_utc(closed))
    configure_case(
        settings,
        threads,
        replace(
            _overlay(closed, start, end),
            fail_env="",
            fail_step="",
        ),
        base,
        focus=cluster_correlations("C05"),
    )
    _expect("E12-breaker", lambda: run_another(settings, 2), BREAKER_OPEN)
    _require_requested(settings, threads[-1], "E12-breaker")
    print_decision(
        settings,
        [threads[-1]],
        str(last_result().get("problem_correlation") or ""),
        "E12-breaker",
        confirmed=True,
        hold_code=BREAKER_OPEN,
        rows_stay_requested=True,
    )


def _approve_after_breaker(
    settings: Settings,
    threads: list[str],
    base: str,
    service: str,
    closed: str,
) -> None:
    moment = _format(parse_utc(closed) + timedelta(days=14, hours=1))
    start, end = thursday_window(moment, service)
    pin(parse_utc(moment))
    configure_case(
        settings,
        threads,
        _overlay(moment, start, end),
        base,
        focus=cluster_correlations("C05"),
    )
    run_another(settings, 3)
    _require_scheduled(settings, threads[-1], "E12-breaker-clear")
    print_decision(
        settings,
        [threads[-1]],
        str(last_result().get("problem_correlation") or ""),
        "E12-breaker-clear",
    )
    print(f"E12 breaker cleared at {moment}")


def _expect(label: str, action, code: str) -> None:
    try:
        action()
    except WorldError as exc:
        if code not in str(exc):
            raise
    else:
        raise WorldError(f"{label} did not hold {code}")


def _require_clause(settings: Settings, clause: str) -> None:
    problem_id = str(last_result().get("problem_id") or "")
    notes = "\n".join(problem_notes(settings, problem_id))
    line = f"Hold {AUTONOMY_CAP}. {clause}"
    if line not in notes:
        raise WorldError(f"E12 hold detail was not {clause}")


def scheduled_approval(change_state: str, states: list[str]) -> bool:
    """Scheduled, with an approved row, and every other row not_required.

    This instance leaves the other approvers not_required. Two approved rows
    for the authority user are still one approval.
    """
    return (
        change_state == "-2"
        and len(states) >= 2
        and "approved" in states
        and all(state in {"approved", "not_required"} for state in states)
    )


def _require_scheduled(settings: Settings, thread_id: str, label: str) -> None:
    change = change_record(settings, thread_id, ["sys_id", "state"])
    states = approval_states(settings, str(change.get("sys_id") or ""))
    if not scheduled_approval(str(change.get("state") or ""), states):
        raise WorldError(f"{label} state={change.get('state') or 'empty'} approvals={states}")


def _require_requested(settings: Settings, thread_id: str, label: str) -> None:
    change = change_record(settings, thread_id, ["sys_id", "state"])
    states = approval_states(settings, str(change.get("sys_id") or ""))
    if "approved" in states or "rejected" in states or "requested" not in states:
        raise WorldError(f"{label} approvals={states}")


def _approved_start(settings: Settings, thread_id: str) -> str:
    change = change_record(settings, thread_id, ["start_date"])
    moment = stamp(change.get("start_date"))
    if not moment:
        raise WorldError("E12 approved change has no start")
    return moment


def _closed_at(settings: Settings, thread_id: str) -> str:
    change = change_record(settings, thread_id, ["closed_at"])
    moment = stamp(change.get("closed_at"))
    if not moment:
        raise WorldError("E12 closed_at was empty")
    print(f"E12 closed_at={moment}")
    return moment


def _within_seven_days(start1: str, start2: str) -> str:
    first, second = start1, start2
    if parse_utc(second) < parse_utc(first):
        first, second = second, first
    gap = parse_utc(second) - parse_utc(first)
    print(f"E12 start1={start1} start2={start2}")
    if gap > timedelta(days=7):
        raise WorldError(f"E12 approved starts are more than 7 days apart {first} {second}")
    return second


def _plus_window(moment: str, *, days: int) -> tuple[str, str]:
    start = parse_utc(moment) + timedelta(days=days)
    return _format(start), _format(start + timedelta(hours=2))


def _format(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")
