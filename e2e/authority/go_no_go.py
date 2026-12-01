"""Go only inside the approved window, with no new P1 or P2, breaker closed, switch off."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from cm_agents.data.import_time import parse_utc
from cm_agents.servicenow.client import ServiceNowError

from e2e.adapters.incident import ref, stamp
from e2e.authority.limits import rebuild
from e2e.authority.reasons import (
    BREAKER_OPEN,
    CRITERION_UNREADABLE,
    KILL_SWITCH,
    OPEN_PRIORITY,
    OUTSIDE_APPROVED_WINDOW,
)
from e2e.errors import WorldError
from e2e.evidence import decision_world
from e2e.instance import http_failure

RULE_NAME = "go_no_go"


@dataclass(frozen=True)
class GoDecision:
    go: bool
    reason_code: str
    reason: str
    simulated_now: str

    def resume(self) -> dict[str, str]:
        choice = "go" if self.go else "no-go"
        return {
            "decision": choice,
            "by": RULE_NAME,
            "reason": self.reason,
            "simulated_now": self.simulated_now,
        }


def evaluate(client: Any, change_id: str, *, authority_user: str) -> GoDecision:
    """Re-read the change. The simulated clock sent with a go is inside the window."""
    try:
        change = client.get_record(
            "change_request",
            change_id,
            fields=["sys_id", "cmdb_ci", "start_date", "end_date", "correlation_id"],
        )
    except ServiceNowError as exc:
        raise http_failure("change read", exc) from None
    start_text = stamp(change.get("start_date"))
    end_text = stamp(change.get("end_date"))
    if not start_text or not end_text:
        return _no(CRITERION_UNREADABLE, "approved window was not readable", "")
    start = parse_utc(start_text)
    end = parse_utc(end_text)
    moment = start + timedelta(minutes=30)
    moment_text = moment.strftime("%Y-%m-%d %H:%M:%S")
    if not (start <= moment <= end):
        return _no(
            OUTSIDE_APPROVED_WINDOW,
            "simulated clock is outside the approved window",
            moment_text,
        )
    try:
        world = decision_world(client)
    except WorldError:
        return _no(CRITERION_UNREADABLE, "service evidence was not readable", moment_text)
    ci_name = world.id_to_name.get(ref(change.get("cmdb_ci")), "")
    service = str(world.ci_index.get(ci_name, {}).get("service") or "")
    if not ci_name or not service:
        return _no(CRITERION_UNREADABLE, "impacted service was not readable", moment_text)
    try:
        ledger = rebuild(
            client,
            world,
            ci_name=ci_name,
            service=service,
            now=moment,
            authority_user=authority_user,
            subject_id=change_id,
        )
    except (ServiceNowError, WorldError):
        return _no(CRITERION_UNREADABLE, "autonomy ledger was not readable", moment_text)
    if ledger.kill_switch:
        return _no(KILL_SWITCH, "approvals are switched off", moment_text)
    if ledger.breaker_open:
        return _no(BREAKER_OPEN, "the breaker is open for this service", moment_text)
    if not ledger.readable:
        return _no(CRITERION_UNREADABLE, "open priority incidents were not readable", moment_text)
    if ledger.open_priority:
        return _no(OPEN_PRIORITY, "a P1 or P2 is open on an impacted service", moment_text)
    return GoDecision(
        go=True,
        reason_code="",
        reason="inside the approved window",
        simulated_now=moment_text,
    )


def _no(code: str, reason: str, moment: str) -> GoDecision:
    return GoDecision(go=False, reason_code=code, reason=reason, simulated_now=moment)
