"""Cap and breaker ledger. Rebuilt from ServiceNow on every decision.

Counts use this build's change threads only. Empty correlation and the other
project's marker are not queried.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from cm_agents.data.import_time import parse_utc
from cm_agents.servicenow.client import ServiceNowError

from e2e.adapters.incident import ref, stamp
from e2e.authority.policy import approvals_enabled, autonomy, load_policy
from e2e.errors import WorldError
from e2e.evidence import DecisionWorld
from e2e.instance import http_failure
from e2e.scenario_records import THREAD_ID
from e2e.scope import select_decision_rows

_OURS = "correlation_idSTARTSWITHSYN-E2E-E2E-"
_ROLLBACK_NOTE = "[agent:deployment] rollback_failed:"
_OPEN_PRIORITY = (
    "active=true^priorityIN1,2^("
    "correlation_idSTARTSWITHSYN-INC-"
    "^ORcorrelation_idSTARTSWITHSYN-CHG-"
    "^ORcorrelation_idSTARTSWITHSYN-OPEN-"
    "^ORcorrelation_idSTARTSWITHSYN-REL-"
    "^ORcorrelation_idSTARTSWITHE2E-INC-"
    "^ORcorrelation_idSTARTSWITHSYN-E2E-E2E-"
    ")"
)


@dataclass(frozen=True)
class Ledger:
    approved_on_service: int
    open_on_ci: int
    breaker_open: bool
    impacted_services: int
    tier: int
    kill_switch: bool
    open_priority: int
    readable: bool
    breaker_evidence: tuple[str, ...] = ()
    seven_day_changes: tuple[str, ...] = ()
    open_ci_changes: tuple[str, ...] = ()


def rebuild(
    client: Any,
    world: DecisionWorld,
    *,
    ci_name: str,
    service: str,
    now: datetime,
    authority_user: str,
    subject_id: str = "",
) -> Ledger:
    """Count this authority's other approvals. An unreadable query is not a pass.

    The change being decided is not an already-open change and does not consume
    its own seven-day slot. Assess has already approved it before Authorize.
    """
    try:
        changes = client.get_records(
            "change_request",
            query=_OURS,
            fields=[
                "sys_id",
                "correlation_id",
                "cmdb_ci",
                "state",
                "type",
                "number",
                "close_code",
                "closed_at",
                "start_date",
            ],
            page_size=50,
            max_records=40,
        )
    except ServiceNowError as exc:
        raise http_failure("autonomy ledger", exc) from None
    if len(changes) >= 40:
        raise WorldError("approval rows exceeded the check")
    ours = [row for row in changes if THREAD_ID.fullmatch(str(row.get("correlation_id") or ""))]
    approved = _approved_ids(client, [str(row.get("sys_id") or "") for row in ours], authority_user)
    week = now - timedelta(days=7)
    breaker_days = int(autonomy()["breaker_days"])
    breaker_start = now - timedelta(days=breaker_days)
    approved_on_service = 0
    open_on_ci = 0
    breaker = False
    rollback_ids: list[str] = []
    rollback_rows: dict[str, dict[str, Any]] = {}
    week_changes: list[str] = []
    open_changes: list[str] = []
    breaker_lines: list[str] = []
    for row in ours:
        change_id = str(row.get("sys_id") or "")
        if subject_id and change_id == subject_id:
            continue
        if change_id not in approved:
            continue
        if str(row.get("type") or "").lower() != "normal":
            continue
        name = world.id_to_name.get(ref(row.get("cmdb_ci")), "")
        info = world.ci_index.get(name, {})
        if str(info.get("service") or "") != service:
            continue
        label = _change_label(row)
        moment = _moment(row)
        if moment is not None and week <= moment <= now:
            approved_on_service += 1
            if label:
                week_changes.append(label)
        if str(row.get("state") or "") != "3" and name == ci_name:
            open_on_ci += 1
            if label:
                open_changes.append(label)
        closed = stamp(row.get("closed_at"))
        if (
            str(row.get("close_code") or "") == "unsuccessful"
            and closed
            and breaker_start <= parse_utc(closed) <= now
        ):
            breaker = True
            if label:
                ended = _window_end(parse_utc(closed), breaker_days)
                breaker_lines.append(
                    f"{label} closed unsuccessful. The window ends {ended}."
                )
        started = stamp(row.get("start_date"))
        if started and breaker_start <= parse_utc(started) <= now:
            rollback_ids.append(change_id)
            rollback_rows[change_id] = row
    marked, rollback_open, rollback_readable = _rollback_marked(client, rollback_ids)
    if rollback_open:
        breaker = True
        named = False
        for change_id in rollback_ids:
            if change_id not in marked:
                continue
            row = rollback_rows.get(change_id) or {}
            label = _change_label(row)
            started = stamp(row.get("start_date"))
            if not label or not started:
                continue
            ended = _window_end(parse_utc(started), breaker_days)
            breaker_lines.append(
                f"{label} recorded a failed rollback. The window ends {ended}."
            )
            named = True
        if not named:
            breaker_lines.append(
                "A failed rollback was recorded. The journal row did not name the change."
            )
    tier = _tier(world, ci_name)
    impacted = 1 if service else 0
    priority, readable = open_priority_count(client, world, service)
    readable = readable and rollback_readable
    return Ledger(
        approved_on_service=approved_on_service,
        open_on_ci=open_on_ci,
        breaker_open=breaker,
        impacted_services=impacted,
        tier=tier,
        kill_switch=not approvals_enabled(),
        open_priority=priority,
        readable=readable,
        breaker_evidence=tuple(breaker_lines),
        seven_day_changes=tuple(week_changes),
        open_ci_changes=tuple(open_changes),
    )


def open_priority_count(client: Any, world: DecisionWorld, service: str) -> tuple[int, bool]:
    """Open P1 or P2 incidents on the service. Other-project rows are not queried."""
    if not service:
        return 0, False
    names = {
        name
        for name, info in world.ci_index.items()
        if info.get("service") == service
    }
    try:
        rows = client.get_records(
            "incident",
            query=_OPEN_PRIORITY,
            fields=["correlation_id", "cmdb_ci", "priority", "active"],
            page_size=100,
            max_records=200,
        )
    except ServiceNowError:
        return 0, False
    kept = select_decision_rows(rows)
    found = 0
    for row in kept:
        name = world.id_to_name.get(ref(row.get("cmdb_ci")), "")
        if name in names:
            found += 1
    return found, True


def rollback_marked(text: str) -> bool:
    """True when a deployment note records a failed rollback."""
    return _ROLLBACK_NOTE in text


def within_caps(ledger: Ledger, *, risk: str) -> str:
    """pass, fail, or unreadable. Limits come from policy.yaml."""
    if not ledger.readable or ledger.tier == 0 or ledger.impacted_services == 0:
        return "unreadable"
    if cap_clause(ledger, risk):
        return "fail"
    return "pass"


def cap_clause(ledger: Ledger, risk: str) -> str:
    """The policy key that the caps failed, or empty when they pass or cannot be read.

    The order matches ``within_caps``: the seven-day cap, then one open change
    per CI, then blast radius, then a tier-1 service that is not low risk.
    """
    if not ledger.readable or ledger.tier == 0 or ledger.impacted_services == 0:
        return ""
    policy = load_policy()
    caps = policy["autonomy"]
    low = str(policy["risk_values"]["low"])
    if ledger.approved_on_service >= int(caps["auto_approved_normal_per_service_per_7_days"]):
        return "auto_approved_normal_per_service_per_7_days"
    if ledger.open_on_ci >= int(caps["open_auto_approved_per_ci"]):
        return "open_auto_approved_per_ci"
    if ledger.impacted_services > int(caps["blast_radius_max_services"]):
        return "blast_radius_max_services"
    if caps["tier1_requires_low_risk"] and ledger.tier == 1 and risk != low:
        return "tier1_requires_low_risk"
    return ""


def _rollback_marked(client: Any, change_ids: list[str]) -> tuple[set[str], bool, bool]:
    """The changes whose journal records a failed rollback.

    The second value is true when at least one note records it. The third is
    false when the journal could not be read. A note with no element id names
    the change only when the query had one change.
    """
    usable = [item for item in change_ids if len(item) == 32]
    if not usable:
        return set(), False, True
    try:
        rows = client.get_table(
            "sys_journal_field",
            query="name=change_request^element=work_notes^element_idIN" + ",".join(usable),
            fields=["value", "element_id"],
            limit=80,
        )
    except ServiceNowError:
        return set(), False, False
    marked = [row for row in rows if rollback_marked(str(row.get("value") or ""))]
    if not marked:
        return set(), False, True
    named = {
        str(row.get("element_id") or "")
        for row in marked
        if len(str(row.get("element_id") or "")) == 32
    }
    if not named and len(usable) == 1:
        named = set(usable)
    return named, True, True


def _change_label(row: dict[str, Any]) -> str:
    number = str(row.get("number") or "").strip()
    if number:
        return number
    return str(row.get("correlation_id") or "").strip()


def _window_end(moment: datetime, days: int) -> str:
    """The last instant at which a failure at ``moment`` keeps the breaker open."""
    return (moment + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def _tier(world: DecisionWorld, ci_name: str) -> int:
    schedule = str(world.ci_index.get(ci_name, {}).get("schedule") or "")
    if "Tier-1" in schedule:
        return 1
    if "Tier-2" in schedule:
        return 2
    return 3 if schedule else 0


def _moment(row: dict[str, Any]) -> datetime | None:
    text = stamp(row.get("start_date")) or stamp(row.get("closed_at"))
    if not text:
        return None
    return parse_utc(text)


def _approved_ids(client: Any, change_ids: list[str], authority_user: str) -> set[str]:
    usable = [item for item in change_ids if len(item) == 32]
    if not usable:
        return set()
    try:
        rows = client.get_table(
            "sysapproval_approver",
            query="sysapprovalIN" + ",".join(usable) + "^state=approved",
            fields=["sysapproval", "approver", "sys_updated_by"],
            limit=40,
        )
    except ServiceNowError as exc:
        raise http_failure("ledger approvals", exc) from None
    if len(rows) >= 40:
        raise WorldError("approval rows exceeded the check")
    names = _user_names(client, [ref(row.get("approver")) for row in rows])
    found: set[str] = set()
    for row in rows:
        name = names.get(ref(row.get("approver"))) or str(row.get("sys_updated_by") or "")
        if name == authority_user:
            found.add(ref(row.get("sysapproval")))
    return found


def _user_names(client: Any, user_ids: list[str]) -> dict[str, str]:
    usable = sorted({item for item in user_ids if len(item) == 32})
    if not usable:
        return {}
    try:
        rows = client.get_table(
            "sys_user",
            query="sys_idIN" + ",".join(usable),
            fields=["sys_id", "user_name"],
            limit=len(usable),
        )
    except ServiceNowError as exc:
        raise http_failure("approval user", exc) from None
    return {
        str(row.get("sys_id") or ""): str(row.get("user_name") or "")
        for row in rows
        if row.get("sys_id")
    }
