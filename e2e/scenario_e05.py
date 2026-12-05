"""E05. The fix fails in production, rolls back, and no other catalog entry exists."""

from __future__ import annotations

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc

from e2e.authority.policy import limit
from e2e.authority.reasons import FIX_FAILED_NO_ALTERNATIVE
from e2e.case_graph import PolicyOverlay, last_result
from e2e.errors import WorldError
from e2e.scenario_common import (
    change_record,
    cluster_correlations,
    configure_case,
    count_problems_on,
    emit_held_report,
    graph_mark,
    guard,
    incident_row,
    print_decision,
    print_usage,
    problem_notes,
    problem_row,
    run_cleaned,
)
from e2e.scenario_e02 import _base_uri, _stamp
from e2e.settings import Settings
from e2e.tick import run_until_idle

_CI = "syn-ful-inventory"
_CLOCK = "2026-10-20 16:00:00"
_START = "2026-10-23 00:00:00"
_END = "2026-10-23 02:00:00"


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E05",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    stamp_at = _stamp(settings)
    before = graph_mark()
    pin(parse_utc(_CLOCK))
    configure_case(
        settings,
        threads,
        PolicyOverlay(
            verify_days=14,
            attempt_limit=2,
            proposed_start=_START,
            proposed_end=_END,
            requested_at=_CLOCK,
            clock=_CLOCK,
            requester="SYN Service Desk",
            fail_env="PROD",
            fail_step="first",
        ),
        _base_uri(settings),
        focus=cluster_correlations("C05"),
    )
    try:
        run_until_idle(settings)
    except WorldError as exc:
        if FIX_FAILED_NO_ALTERNATIVE not in str(exc):
            raise
    else:
        raise WorldError("E05 did not hold")
    result = last_result()
    key = str(result.get("problem_correlation") or "")
    if len(threads) != 1:
        raise WorldError(f"E05 threads={len(threads)}")
    if count_problems_on(settings, _CI) != 1:
        raise WorldError(f"E05 problems={count_problems_on(settings, _CI)}")
    change = change_record(
        settings,
        threads[0],
        ["sys_id", "state", "close_code"],
    )
    if str(change.get("state") or "") != "3" or str(change.get("close_code") or "") != (
        "unsuccessful"
    ):
        raise WorldError(
            "E05 close="
            f"{change.get('state') or 'empty'}/{change.get('close_code') or 'empty'}"
        )
    caused = incident_row(
        settings,
        threads[0],
        ["state", "parent", "u_caused_by"],
    )
    if _ref(caused.get("u_caused_by")) != str(change.get("sys_id") or ""):
        raise WorldError("E05 u_caused_by was not the change")
    problem = problem_row(settings, key)
    if _ref(caused.get("parent")) != str(problem.get("sys_id") or ""):
        raise WorldError("E05 incident was not linked to the problem")
    if str(caused.get("state") or "") == "6":
        raise WorldError("E05 caused-by incident was resolved")
    notes = "\n".join(problem_notes(settings, str(problem.get("sys_id") or "")))
    attempt = f"Attempt 1 of {limit('fix_attempts')}."
    if attempt not in notes:
        raise WorldError("E05 attempt count was not on the problem")
    print_decision(
        settings,
        threads,
        key,
        "E05",
        confirmed=True,
        hold_code=FIX_FAILED_NO_ALTERNATIVE,
        deployed=True,
    )
    print(f"E05 hold={FIX_FAILED_NO_ALTERNATIVE} problems=1 changes=1")
    emit_held_report()
    print_usage("E05", before)
    guard(settings, threads, correlations, stamp_at, "E05")


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")
