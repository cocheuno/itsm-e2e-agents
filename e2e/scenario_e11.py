"""E11. Signals that disagree stay unconfirmed. No article and no change."""

from __future__ import annotations

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc

from e2e.authority.reasons import RCA_UNCONFIRMED
from e2e.case_graph import Hooks, PolicyOverlay, configure, last_result
from e2e.counts import snapshot
from e2e.errors import WorldError
from e2e.instance import open_client
from e2e.scenario_common import cluster_correlations, guard, print_decision, run_cleaned
from e2e.scenario_e02 import _base_uri, _stamp
from e2e.settings import Settings
from e2e.tick import run_until_idle

_CLOCK = "2026-10-21 23:00:00"


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E11",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    stamp_at = _stamp(settings)
    pin(parse_utc(_CLOCK))
    configure(
        Hooks(
            overlay=PolicyOverlay(
                verify_days=14,
                attempt_limit=2,
                proposed_start="2026-11-11 01:00:00",
                proposed_end="2026-11-11 03:00:00",
                requested_at=_CLOCK,
                clock=_CLOCK,
                requester="SYN Service Desk",
            ),
            base_uri=_base_uri(settings),
            threads=threads,
            focus=cluster_correlations("C11"),
        )
    )
    try:
        run_until_idle(settings)
    except WorldError as exc:
        if RCA_UNCONFIRMED not in str(exc):
            raise
    else:
        raise WorldError("E11 was not held")
    result = last_result()
    if result.get("article_number") or result.get("change_number"):
        raise WorldError("E11 published an article or a change")
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        counts = snapshot(admin)
    if counts["articles"] != 1 or counts["changes"] != 0:
        raise WorldError(f"E11 articles={counts['articles']} changes={counts['changes']}")
    print_decision(
        settings,
        threads,
        str(result.get("problem_correlation") or ""),
        "E11",
        confirmed=False,
        hold_code=RCA_UNCONFIRMED,
    )
    print(f"E11 hold={RCA_UNCONFIRMED}")
    guard(settings, threads, correlations, stamp_at, "E11")
