"""E06. The burst opens nothing, the decoy is held, and the cache cluster publishes."""

from __future__ import annotations

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc

from e2e.authority.reasons import RCA_UNCONFIRMED
from e2e.case_graph import Hooks, PolicyOverlay, clear_hooks, configure, last_result
from e2e.counts import format_counts, snapshot
from e2e.errors import WorldError
from e2e.instance import open_client
from e2e.scenario_common import (
    cluster_correlations,
    count_problems_on,
    guard,
    print_decision,
    problem_row,
    run_cleaned,
)
from e2e.scenario_e02 import _base_uri, _stamp
from e2e.settings import Settings
from e2e.tick import run_tick, run_until_idle


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E06",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    stamp_at = _stamp(settings)
    base = _base_uri(settings)
    _burst(settings)
    decoy_key = _held(settings, base, "D08", "2026-10-20 23:00:00", "E06 decoy")
    print_decision(
        settings,
        threads,
        decoy_key,
        "E06 decoy",
        confirmed=False,
        hold_code=RCA_UNCONFIRMED,
    )
    _cache(settings, threads, base)
    guard(settings, threads, correlations, stamp_at, "E06")


def _burst(settings: Settings) -> None:
    pin(parse_utc("2026-10-20 23:00:00"))
    configure(Hooks(focus=cluster_correlations("D04")))
    run_tick(settings)
    clear_hooks()
    _expect_counts(settings, problems=1, articles=1, changes=0)
    if count_problems_on(settings, "syn-pay-gateway") != 0:
        raise WorldError("the burst opened a problem")
    print("E06 burst opened nothing")


def _held(settings: Settings, base: str, cluster: str, clock: str, label: str) -> str:
    pin(parse_utc(clock))
    configure(
        Hooks(
            overlay=_overlay(clock),
            base_uri=base,
            focus=cluster_correlations(cluster),
        )
    )
    try:
        run_tick(settings)
    except WorldError as exc:
        if RCA_UNCONFIRMED not in str(exc):
            raise
    else:
        raise WorldError(f"{label} was not held")
    key = str(last_result().get("problem_correlation") or "")
    _expect_counts(settings, problems=None, articles=1, changes=0)
    row = problem_row(settings, key)
    if str(row.get("state") or "") == "107":
        raise WorldError(f"{label} closed the problem")
    print(f"{label} hold={RCA_UNCONFIRMED}")
    return key


def _cache(settings: Settings, threads: list[str], base: str) -> None:
    clear_hooks()
    clock = "2026-10-22 23:00:00"
    pin(parse_utc(clock))
    configure(
        Hooks(
            overlay=_overlay(clock),
            base_uri=base,
            threads=threads,
            focus=cluster_correlations("C06"),
        )
    )
    run_until_idle(settings)
    result = last_result()
    if result.get("change_number") or result.get("rfc_set"):
        raise WorldError("the cache cluster raised a change")
    if not result.get("article_number"):
        raise WorldError("known error article was empty")
    row = problem_row(settings, str(result.get("problem_correlation") or ""))
    if str(row.get("state") or "") != "103":
        raise WorldError(f"cache problem_state={row.get('state') or 'empty'}")
    if str(row.get("known_error") or "").lower() not in {"true", "1"}:
        raise WorldError("known error was not set")
    _expect_counts(settings, problems=None, articles=2, changes=0)
    print_decision(settings, threads, str(result.get("problem_correlation") or ""), "E06 cache")
    print(f"E06 cache article={result.get('article_number')} change=none")


def _overlay(clock: str) -> PolicyOverlay:
    return PolicyOverlay(
        verify_days=14,
        attempt_limit=2,
        proposed_start="2026-11-11 01:00:00",
        proposed_end="2026-11-11 03:00:00",
        requested_at=clock,
        clock=clock,
        requester="SYN Service Desk",
    )


def _expect_counts(
    settings: Settings,
    *,
    problems: int | None,
    articles: int,
    changes: int,
) -> None:
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        counts = snapshot(admin)
    if problems is not None and counts["problems"] != problems:
        raise WorldError(f"problems={counts['problems']}")
    if counts["articles"] != articles or counts["changes"] != changes:
        raise WorldError(format_counts(counts))
