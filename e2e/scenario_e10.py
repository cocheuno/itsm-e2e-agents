"""E10. The kill switch holds an approval. Triage and known-error publish still run.

The switch is a scenario overlay. policy.yaml stays approvals-enabled.
"""

from __future__ import annotations

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc

from e2e.authority.reasons import KILL_SWITCH
from e2e.case_graph import PolicyOverlay, last_result
from e2e.data.arrivals import e01_arrival
from e2e.errors import WorldError
from e2e.scenario_common import (
    cluster_correlations,
    configure_case,
    emit_held_report,
    graph_mark,
    guard,
    incident_row,
    print_decision,
    print_usage,
    problem_row,
    run_cleaned,
)
from e2e.scenario_e02 import _base_uri, _stamp
from e2e.settings import Settings
from e2e.simulator.deliver import deliver_arrivals
from e2e.tick import run_until_idle

_CLOCK = "2026-10-24 16:00:00"
_START = "2026-10-30 00:00:00"
_END = "2026-10-30 02:00:00"


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E10",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    arrival = e01_arrival()
    correlation = str(arrival["correlation_id"])
    correlations.append(correlation)
    stamp_at = _stamp(settings)
    before = graph_mark()
    deliver_arrivals(settings, [arrival])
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
            approvals_enabled=False,
        ),
        _base_uri(settings),
        focus=cluster_correlations("C12a"),
    )
    try:
        run_until_idle(settings)
    except WorldError as exc:
        if KILL_SWITCH not in str(exc):
            raise
    else:
        raise WorldError("E10 did not hold")
    result = last_result()
    key = str(result.get("problem_correlation") or "")
    if not key:
        raise WorldError("E10 opened no problem")
    if not str(result.get("article_number") or ""):
        raise WorldError("E10 published no known error")
    known = str(problem_row(settings, key).get("known_error") or "").lower()
    if known not in {"true", "1"}:
        raise WorldError(f"E10 known_error={known or 'empty'}")
    if len(threads) != 1:
        raise WorldError(f"E10 threads={len(threads)}")
    incident = incident_row(
        settings,
        correlation,
        ["state", "close_code", "parent"],
    )
    state = str(incident.get("state") or "")
    close_code = str(incident.get("close_code") or "")
    parent = _ref(incident.get("parent"))
    if state != "6" or close_code != "Workaround provided" or len(parent) != 32:
        raise WorldError(
            f"E10 arrival state={state or 'empty'} close={close_code or 'empty'}"
        )
    print_decision(
        settings,
        threads,
        key,
        "E10",
        confirmed=True,
        hold_code=KILL_SWITCH,
        rows_stay_requested=True,
    )
    print(f"E10 hold={KILL_SWITCH} known_error=published arrival_state={state}")
    emit_held_report()
    print_usage("E10", before)
    guard(settings, threads, correlations, stamp_at, "E10")


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")
