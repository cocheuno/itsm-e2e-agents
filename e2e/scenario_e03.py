"""E03. A tier-1 P1 raises an emergency change and the authority holds it.

The incident stays open. Restoration depends on the held change.
"""

from __future__ import annotations

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc

from e2e.authority.reasons import EMERGENCY_NOT_DELEGATED
from e2e.case_graph import PolicyOverlay, last_result
from e2e.data.arrivals import e03_arrival
from e2e.data.fixtures import tier1_cis
from e2e.errors import WorldError
from e2e.scenario_common import (
    change_record,
    configure_case,
    emit_held_report,
    graph_mark,
    guard,
    incident_row,
    print_decision,
    print_usage,
    run_cleaned,
)
from e2e.scenario_e02 import _base_uri, _stamp
from e2e.settings import Settings
from e2e.simulator.deliver import deliver_arrivals
from e2e.tick import run_until_idle

_CLOCK = "2026-10-24 19:00:00"
_START = "2026-10-30 00:00:00"
_END = "2026-10-30 02:00:00"


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E03",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    arrival = e03_arrival()
    correlation = str(arrival["correlation_id"])
    correlations.append(correlation)
    if str(arrival["cmdb_ci"]) not in tier1_cis():
        raise WorldError("E03 CI is not tier-1")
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
            major=True,
        ),
        _base_uri(settings),
        focus=frozenset({correlation}),
    )
    try:
        run_until_idle(settings)
    except WorldError as exc:
        if EMERGENCY_NOT_DELEGATED not in str(exc):
            raise
    else:
        raise WorldError("E03 did not hold")
    result = last_result()
    key = str(result.get("problem_correlation") or "")
    if not key:
        raise WorldError("E03 opened no problem")
    row = incident_row(
        settings,
        correlation,
        ["sys_id", "state", "priority", "number"],
    )
    state = str(row.get("state") or "")
    if state in {"6", "7"}:
        raise WorldError(f"E03 incident state={state}")
    if len(threads) != 1:
        raise WorldError(f"E03 threads={len(threads)}")
    change = change_record(
        settings,
        threads[0],
        ["sys_id", "type", "parent", "state"],
    )
    if str(change.get("type") or "").lower() != "emergency":
        raise WorldError(f"E03 type={change.get('type') or 'empty'}")
    if _ref(change.get("parent")) != str(row.get("sys_id") or ""):
        raise WorldError("E03 change is not linked to the incident")
    print_decision(
        settings,
        threads,
        key,
        "E03",
        confirmed=False,
        hold_code=EMERGENCY_NOT_DELEGATED,
        rows_stay_requested=True,
    )
    print(
        f"E03 hold={EMERGENCY_NOT_DELEGATED} incident_state={state} "
        f"priority={row.get('priority') or 'empty'}"
    )
    emit_held_report()
    print_usage("E03", before)
    guard(settings, threads, correlations, stamp_at, "E03")


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")
