"""E01. One new incident matches the seeded known error.

No new problem is opened and no change is raised.
"""

from __future__ import annotations

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc

from e2e.data.arrivals import e01_arrival
from e2e.errors import WorldError
from e2e.scenario_common import (
    graph_mark,
    guard,
    incident_row,
    print_decision,
    print_usage,
    run_cleaned,
)
from e2e.scenario_e02 import _stamp
from e2e.settings import Settings
from e2e.simulator.deliver import deliver_arrivals
from e2e.tick import run_tick

_CLOCK = "2026-10-24 16:00:00"


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E01",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    arrival = e01_arrival()
    correlations.append(str(arrival["correlation_id"]))
    stamp_at = _stamp(settings)
    before = graph_mark()
    deliver_arrivals(settings, [arrival])
    pin(parse_utc(_CLOCK))
    run_tick(settings)
    row = incident_row(
        settings,
        str(arrival["correlation_id"]),
        ["state", "close_code", "parent"],
    )
    state = str(row.get("state") or "")
    close_code = str(row.get("close_code") or "")
    if state != "6" or close_code != "Workaround provided":
        raise WorldError(f"E01 state={state or 'empty'} close={close_code or 'empty'}")
    if len(_ref(row.get("parent"))) != 32:
        raise WorldError("E01 parent was empty")
    if threads:
        raise WorldError(f"E01 threads={len(threads)}")
    print_decision(settings, threads, "", "E01")
    print(f"E01 state={state} close={close_code} parent=set hold=")
    _during(settings)
    print_usage("E01", before)
    guard(settings, threads, correlations, stamp_at, "E01")


def _during(settings: Settings) -> None:
    """The arrival is the one extra incident. Problems, articles, and changes stay seeded."""
    from e2e.counts import format_counts, snapshot
    from e2e.instance import open_client
    from e2e.scenario_e02 import SEEDED

    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        counts = snapshot(admin)
    expected = dict(SEEDED)
    expected["incidents"] = SEEDED["incidents"] + 1
    for key, value in expected.items():
        if counts[key] != value:
            raise WorldError(f"seeded state required during {format_counts(counts)}")
    print(f"E01 during {format_counts(counts)}")


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")
