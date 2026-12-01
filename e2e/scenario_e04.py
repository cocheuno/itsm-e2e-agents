"""E04. A standard template change. No approval row is created."""

from __future__ import annotations

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc
from cm_agents.enablement.windows import inside_maintenance
from cm_agents.servicenow.client import ServiceNowError

from e2e.adapters.incident import stamp
from e2e.case_graph import Hooks, PolicyOverlay, configure, last_result
from e2e.errors import WorldError
from e2e.instance import http_failure, open_client
from e2e.scenario_common import (
    cluster_correlations,
    guard,
    print_decision,
    run_cleaned,
)
from e2e.scenario_e02 import _base_uri, _stamp
from e2e.settings import Settings
from e2e.tick import run_until_idle

TEMPLATE = "SYN Standard restart application service"
_CLOCK = "2026-10-19 23:00:00"
# The catalog service is SYN Online Store, tier 1. The graph keeps a standard
# change inside Saturday 22:00 through Sunday 04:00 Eastern. The pinned clock
# is the window start, so deployment does not see a moved window.
_WINDOW_START = "2026-11-15 03:00:00"
_WINDOW_END = "2026-11-15 05:00:00"
_SERVICE_TIER = 1
_OVERLAY = PolicyOverlay(
    verify_days=14,
    attempt_limit=2,
    proposed_start=_WINDOW_START,
    proposed_end=_WINDOW_END,
    requested_at=_WINDOW_START,
    clock=_CLOCK,
    requester="SYN Service Desk",
)


def run(settings: Settings, threads: list[str]) -> None:
    run_cleaned(
        settings,
        threads,
        "E04",
        lambda correlations: _execute(settings, threads, correlations),
    )


def _execute(settings: Settings, threads: list[str], correlations: list[str]) -> None:
    stamp_at = _stamp(settings)
    pin(parse_utc(_CLOCK))
    configure(
        Hooks(
            overlay=_OVERLAY,
            base_uri=_base_uri(settings),
            threads=threads,
            focus=cluster_correlations("C04"),
        )
    )
    run_until_idle(settings)
    result = last_result()
    if result.get("problem_state") != "107":
        raise WorldError(f"problem_state={result.get('problem_state')}")
    _assert_standard(settings, threads)
    print_decision(settings, threads, str(result.get("problem_correlation") or ""), "E04")
    guard(settings, threads, correlations, stamp_at, "E04")


def _assert_standard(settings: Settings, threads: list[str]) -> None:
    if len(threads) != 1:
        raise WorldError(f"E04 threads={len(threads)}")
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        try:
            changes = agent.get_table(
                "change_request",
                query=f"correlation_id={threads[0]}",
                fields=["sys_id", "type", "state", "close_code", "start_date", "end_date"],
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("change read", exc) from None
        if len(changes) != 1:
            raise WorldError(f"E04 changes={len(changes)}")
        change = changes[0]
        if str(change.get("type") or "").lower() != "standard":
            raise WorldError(f"type={change.get('type') or 'empty'}")
        if str(change.get("state") or "") != "3" or str(change.get("close_code") or "") != (
            "successful"
        ):
            raise WorldError("standard change did not close successful")
        change_id = str(change.get("sys_id") or "")
        try:
            approvals = agent.get_table(
                "sysapproval_approver",
                query=f"sysapproval={change_id}",
                fields=["state"],
                limit=5,
            )
        except ServiceNowError as exc:
            raise http_failure("approval rows", exc) from None
        if approvals:
            raise WorldError(f"standard approvals={len(approvals)}")
        start = parse_utc(stamp(change.get("start_date")))
        end = parse_utc(stamp(change.get("end_date")))
        if not inside_maintenance(start, end, _SERVICE_TIER):
            raise WorldError("standard change is outside the maintenance window")
        try:
            notes = agent.get_table(
                "sys_journal_field",
                query=f"name=change_request^element=work_notes^element_id={change_id}",
                fields=["value"],
                limit=40,
            )
        except ServiceNowError as exc:
            raise http_failure("change notes", exc) from None
    phrase = f"standard template {TEMPLATE}"
    if not any(phrase in str(row.get("value") or "") for row in notes):
        raise WorldError("standard template name was not on the change")
    print(f"E04 template={TEMPLATE} approvals=0 window=maintenance")
