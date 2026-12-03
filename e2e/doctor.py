"""Read-only check: instance, email, the logins that exist, and the change seed."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from cm_agents.discover import evaluate_outbound_email
from cm_agents.servicenow.client import ServiceNowClient, ServiceNowError

from e2e.fields import prime
from e2e.instance import CheckingClient
from e2e.pins import PinsError, pin_mismatches
from e2e.scope import OTHER_PROJECT_USERS
from e2e.seed_match import change_seed_field_report
from e2e.settings import Settings

BUILD_QUERY = "nameINglide.buildname,glide.buildtag,glide.war"
BUILD_FALLBACK_QUERY = "nameSTARTSWITHglide.build^ORname=glide.war"
# Effective query of "Update Incident when Problem closes". The script also
# adds problem_id, which is not a field on incident, so the platform ignores
# that term. State 3 is Awaiting Problem and hold reason 3 is awaiting a problem.
CLOSE_SCRIPT_QUERY = "state=3^hold_reason=3"
# The 2026-11-30 17:00:04 problem.ke_associated wave was restored. A processed
# stamp later than this fails the doctor. The November repair is earlier.
KE_REPAIRED_THROUGH = "2026-11-30 17:00:04"
KE_EVENT = "problem.ke_associated"
_LOGIN_FIELDS = (
    ("change agent", "sn_agent_user", "sn_agent_password"),
    ("incident user", "sn_incident_user", "sn_incident_password"),
    ("problem user", "sn_problem_user", "sn_problem_password"),
    ("authority user", "sn_authority_user", "sn_authority_password"),
)


@dataclass
class DoctorReport:
    lines: list[str]
    ok: bool

    def text(self) -> str:
        return "\n".join(self.lines)


def doctor_ok(
    *,
    admin_ok: bool,
    email_ok: bool,
    agent_login: str,
    seed_changes: int,
    pins_ok: bool,
    present_users_ok: bool = True,
    close_script_targets: int = 0,
    ke_clear: bool = True,
    seed_fields_ok: bool = True,
) -> bool:
    """The three Phase 1 users may be absent. A user that exists must log in.

    close_script_targets is how many incidents a problem close would resolve.
    A non-zero count fails the doctor so it cannot pass unnoticed. A later
    known-error event or a change-seed field mismatch fails it too. A warn
    about the other project's recent writes does not.
    """
    return (
        admin_ok
        and email_ok
        and agent_login == "ok"
        and seed_changes > 0
        and pins_ok
        and present_users_ok
        and close_script_targets == 0
        and ke_clear
        and seed_fields_ok
    )


def run_doctor(settings: Settings) -> DoctorReport:
    lines: list[str] = []
    pins_ok = _pins(lines)
    admin_ok = False
    email_ok = False
    seed_changes = 0
    agent_login = "not checked"
    present_users_ok = True
    close_script_targets = 0
    ke_clear = True
    seed_fields_ok = True
    with CheckingClient(
        settings.sn_instance_url,
        settings.sn_admin_user,
        settings.sn_admin_password,
        secrets=settings.secret_values(),
        timeout=180,
    ) as admin:
        try:
            admin.request("GET", "/api/now/ui/user/current")
        except ServiceNowError as exc:
            if exc.status_code in (401, 403):
                lines.append("admin login: failed")
                return DoctorReport(lines, ok=False)
            raise
        prime(admin)
        build_rows = _build_properties(admin)
        admin_ok = True
        lines.append("admin login: ok")
        lines.append(_build_line(build_rows))
        email_ok, email_line = _email(admin)
        lines.append(email_line)
        seed_changes, seed_incidents, seed_cis = _seed_counts(admin)
        lines.append(
            "change seed:"
            f" SYN-CHG-={seed_changes} SYN-INC-={seed_incidents} syn-ci={seed_cis}"
        )
        close_script_targets = _close_script_targets(admin)
        lines.append(
            "problem close would resolve:"
            f" {close_script_targets}"
            " script=Update Incident when Problem closes"
            f" query={CLOSE_SCRIPT_QUERY}"
        )
        ke_clear, ke_line = _known_error_event(admin)
        lines.append(ke_line)
        seed_fields_ok, seed_line = _seed_fields(admin)
        lines.append(seed_line)
        lines.extend(_other_project_writes(admin))
        for label, user_attr, _password_attr in _LOGIN_FIELDS:
            user_name = getattr(settings, user_attr)
            rows = admin.get_table(
                "sys_user",
                query=f"user_name={user_name}",
                fields=["sys_id", "active"],
                limit=1,
            )
            if not rows:
                lines.append(f"{label}: absent")
                if label == "change agent":
                    agent_login = "absent"
                continue
            status = _login(settings, user_attr, _password_attr)
            lines.append(f"{label} login: {status}")
            if label == "change agent":
                agent_login = status
            elif status != "ok":
                present_users_ok = False
    ok = doctor_ok(
        admin_ok=admin_ok,
        email_ok=email_ok,
        agent_login=agent_login,
        seed_changes=seed_changes,
        pins_ok=pins_ok,
        present_users_ok=present_users_ok,
        close_script_targets=close_script_targets,
        ke_clear=ke_clear,
        seed_fields_ok=seed_fields_ok,
    )
    lines.append("doctor: ok" if ok else "doctor: failed")
    return DoctorReport(lines, ok=ok)


def _pins(lines: list[str]) -> bool:
    try:
        mismatches = pin_mismatches()
    except PinsError as exc:
        lines.append(f"pins: {exc}")
        return False
    if mismatches:
        for line in mismatches:
            lines.append(f"pins: {line}")
        return False
    lines.append("pins: match")
    return True


def _login(settings: Settings, user_attr: str, password_attr: str) -> str:
    try:
        with ServiceNowClient(
            settings.sn_instance_url,
            getattr(settings, user_attr),
            getattr(settings, password_attr),
            secrets=settings.secret_values(),
        ) as client:
            client.request("GET", "/api/now/ui/user/current")
    except ServiceNowError as exc:
        if exc.status_code in (401, 403):
            return f"failed HTTP {exc.status_code}"
        raise
    return "ok"


def _email(client: ServiceNowClient) -> tuple[bool, str]:
    try:
        rows = client.get_table(
            "sys_properties",
            query="nameINglide.email.smtp.active,glide.email.read.active",
            fields=["name", "value"],
            limit=10,
        )
    except ServiceNowError:
        return False, "email: properties could not be read"
    properties = {str(row.get("name")): str(row.get("value") or "") for row in rows}
    try:
        accounts = client.get_table(
            "sys_email_account",
            query="active=true",
            fields=["sys_id"],
            limit=20,
        )
        active = len(accounts)
    except ServiceNowError:
        return False, "email: account query failed"
    allowed, reason = evaluate_outbound_email(properties, active)
    if allowed:
        return True, "email: off"
    return False, f"email: blocked ({reason})"


def _close_script_targets(client: ServiceNowClient) -> int:
    try:
        return client.count("incident", CLOSE_SCRIPT_QUERY)
    except ServiceNowError:
        return -1


def _known_error_event(client: ServiceNowClient) -> tuple[bool, str]:
    """Fail when problem.ke_associated was processed after the recorded repair."""
    try:
        rows = client.get_table(
            "sysevent",
            query=(
                f"name={KE_EVENT}^processed>{KE_REPAIRED_THROUGH}^ORDERBYDESCprocessed"
            ),
            fields=["processed"],
            limit=20,
        )
    except ServiceNowError:
        return False, "problem.ke_associated: could not be read"
    if not rows:
        return True, f"problem.ke_associated: none since {KE_REPAIRED_THROUGH}"
    stamps = [str(row.get("processed") or "") for row in rows if row.get("processed")]
    latest = max(stamps)
    earliest = min(stamps)
    noted = _noted_incidents(client, earliest)
    return False, (
        f"problem.ke_associated processed={latest}"
        f" noted_incidents={noted}"
    )


def _noted_incidents(client: ServiceNowClient, since: str) -> int:
    query = (
        "name=incident^element=work_notes^sys_created_by=system"
        f"^sys_created_on>={since}^valueLIKEKnown Error"
    )
    seen: set[str] = set()
    offset = 0
    while offset <= 5000:
        try:
            page = client.get_table(
                "sys_journal_field",
                query=query,
                fields=["element_id"],
                limit=200,
                offset=offset,
            )
        except ServiceNowError:
            return -1
        for row in page:
            element_id = str(row.get("element_id") or "")
            if len(element_id) == 32:
                seen.add(element_id)
        if len(page) < 200:
            return len(seen)
        offset += 200
    return len(seen)


def _seed_fields(client: ServiceNowClient) -> tuple[bool, str]:
    try:
        matched, expected, new_ok, bad = change_seed_field_report(client)
    except ServiceNowError:
        return False, "change seed incidents: could not be read"
    if matched == expected == 164 and new_ok == 6 and not bad:
        return True, f"change seed incidents: match={matched} of {expected} new={new_ok}"
    detail = " ".join(f"{field}={count}" for field, count in sorted(bad.items()))
    return False, (
        f"change seed incidents: match={matched} of {expected} new={new_ok} {detail}".rstrip()
    )


def _other_project_writes(client: ServiceNowClient) -> list[str]:
    """Warn, and do not fail, when the other project's users wrote recently."""
    try:
        clock_rows = client.get_table(
            "sysevent",
            query="ORDERBYDESCsys_created_on",
            fields=["sys_created_on"],
            limit=1,
        )
    except ServiceNowError:
        return ["shared instance: recent-write check could not be read"]
    if not clock_rows:
        return ["shared instance: recent-write check could not be read"]
    now_text = str(clock_rows[0].get("sys_created_on") or "")[:19]
    try:
        now = datetime.strptime(now_text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ["shared instance: recent-write check could not be read"]
    cutoff = (now - timedelta(minutes=60)).strftime("%Y-%m-%d %H:%M:%S")
    users = ",".join(OTHER_PROJECT_USERS)
    try:
        rows = client.get_table(
            "sys_audit",
            query=f"sys_created_byIN{users}^sys_created_on>={cutoff}^ORDERBYDESCsys_created_on",
            fields=["sys_created_by", "sys_created_on"],
            limit=40,
        )
    except ServiceNowError:
        return ["shared instance: recent-write check could not be read"]
    if not rows:
        return ["shared instance: no writes by the other project in the last 60 minutes"]
    named = sorted(
        {str(row.get("sys_created_by") or "") for row in rows if row.get("sys_created_by")}
    )
    last = str(rows[0].get("sys_created_on") or "")
    return [
        "shared instance warn: "
        f"users={','.join(named)} last_write={last}"
    ]


def _seed_counts(client: ServiceNowClient) -> tuple[int, int, int]:
    changes = client.count("change_request", "correlation_idSTARTSWITHSYN-CHG-")
    incidents = client.count("incident", "correlation_idSTARTSWITHSYN-INC-")
    cis = client.count("cmdb_ci", "nameSTARTSWITHsyn-")
    return changes, incidents, cis


def _build_properties(client: ServiceNowClient) -> list[dict[str, object]]:
    rows = client.get_table(
        "sys_properties",
        query=BUILD_QUERY,
        fields=["name", "value"],
        limit=10,
    )
    if rows:
        return rows
    return client.get_table(
        "sys_properties",
        query=BUILD_FALLBACK_QUERY,
        fields=["name", "value"],
        limit=20,
    )


def _build_line(rows: list[dict[str, object]]) -> str:
    values = {str(row.get("name")): str(row.get("value") or "") for row in rows}
    name = values.get("glide.buildname")
    tag = values.get("glide.buildtag")
    if name or tag:
        return f"instance build: {name or 'unknown'} ({tag or 'unknown'})"
    war = values.get("glide.war")
    if war:
        return (
            "instance build: glide.buildname and glide.buildtag were not found; "
            f"glide.war={war}"
        )
    return "instance build: not found"
