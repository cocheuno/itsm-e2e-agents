"""List held cases from ServiceNow. This command does not decide one.

The problem user reads the problem. The authority user reads the work notes.
The change user reads the change number and the service-user names. Admin
loads the dictionary for this process and does not read a decision. A held
case whose assignment is not one of this build's service users fails the
report.
"""

from __future__ import annotations

from typing import Any

from cm_agents.servicenow.client import ServiceNowError

from e2e.authority.reasons import HOLDS
from e2e.case_graph import case_id_for
from e2e.counts import PROBLEMS
from e2e.errors import WorldError
from e2e.instance import http_failure, open_client
from e2e.settings import Settings

_SERVICE_USERS = (
    "syn.svc.incident_agent",
    "syn.svc.problem_agent",
    "syn.svc.change_agents",
    "syn.svc.change_authority",
)


def report_held_from(source: str) -> int:
    """List every hold note in a capture. This does not call ServiceNow.

    The capture has the note text, its time, the problem number, the change
    number, and the problem correlation. It does not have ``assigned_to``, so
    the service-user check is not repeated.
    """
    from e2e.reports.metric_capture import display_path, load_capture

    records, _names = load_capture(source)
    print(f"population=metrics file {display_path(source)}")
    print("held assignment=not captured")
    problems = [row for row in records.get("problems") or [] if isinstance(row, dict)]
    problems.sort(key=lambda row: (str(row.get("scenario") or ""), str(row.get("number") or "")))
    listed = 0
    missing_case = False
    for problem in problems:
        case_id = _case_label(str(problem.get("correlation") or ""))
        if case_id == "not_in_capture":
            missing_case = True
        change = str(problem.get("change") or "") or "none"
        number = str(problem.get("number") or "empty")
        for reason, evidence, moment in _hold_notes(problem):
            print(
                f"held case={case_id} problem={number} "
                f"change={change} reason={reason} time={moment or 'empty'}"
            )
            print("held evidence:")
            print(evidence)
            listed += 1
    if missing_case:
        print("held case_id=not in the capture")
    print(f"held notes={listed}")
    if listed == 0:
        print("held notes=none in the capture")
        return 1
    return 0


def report_held(settings: Settings) -> int:
    """Print every open held problem. Return 0 when each one names a hold code."""
    # Practice users cannot read sys_dictionary. This process has not run doctor.
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password):
        pass
    with (
        open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as problems,
        open_client(
            settings, settings.sn_authority_user, settings.sn_authority_password
        ) as authority,
        open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent,
    ):
        rows = _problems(problems)
        service_ids = _service_ids(agent)
        listed = 0
        for row in rows:
            if str(row.get("state") or "") == "107":
                continue
            problem_id = str(row.get("sys_id") or "")
            notes = _notes(authority, problem_id)
            chosen = _latest_hold(notes)
            if chosen is None:
                continue
            reason, evidence, moment = chosen
            if reason not in HOLDS:
                raise WorldError(f"held reason was not in the list {reason or 'empty'}")
            _assert_agent(row, service_ids)
            case_id = case_id_for(str(row.get("correlation_id") or ""))
            change = _change_number(agent, _ref(row.get("rfc")))
            print(
                f"held case={case_id} problem={row.get('number') or 'empty'} "
                f"change={change} reason={reason} time={moment or 'empty'}"
            )
            print("held evidence:")
            print(evidence)
            print("held depends_on_person=no")
            listed += 1
    print(f"held cases={listed}")
    if listed == 0:
        raise WorldError("held report found no held case")
    return 0


def _problems(reader: Any) -> list[dict[str, Any]]:
    try:
        return reader.get_records(
            "problem",
            query=PROBLEMS,
            fields=[
                "sys_id",
                "number",
                "state",
                "rfc",
                "correlation_id",
                "assigned_to",
            ],
            page_size=50,
            max_records=50,
        )
    except ServiceNowError as exc:
        raise http_failure("held problems", exc) from None


def _notes(reader: Any, problem_id: str) -> list[dict[str, Any]]:
    try:
        return reader.get_table(
            "sys_journal_field",
            query=f"name=problem^element=work_notes^element_id={problem_id}",
            fields=["value", "sys_created_on"],
            limit=80,
        )
    except ServiceNowError as exc:
        raise http_failure("held notes", exc) from None


def _hold_notes(problem: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Every hold note on one problem: reason, evidence, time. Oldest first."""
    found: list[tuple[str, str, str]] = []
    for text, moment in _note_pairs(problem):
        reason = _reason(text)
        if not reason:
            continue
        found.append((moment, reason, text))
    found.sort()
    return [(reason, text, moment) for moment, reason, text in found]


def _note_pairs(problem: dict[str, Any]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for item in problem.get("note_rows") or []:
        if isinstance(item, dict):
            text = str(item.get("value") or "").strip()
            moment = str(item.get("sys_created_on") or "")[:19]
        elif isinstance(item, (list, tuple)) and item:
            text = str(item[0] or "").strip()
            moment = str(item[1] if len(item) > 1 else "")[:19]
        else:
            continue
        if text:
            pairs.append((text, moment))
    return pairs


def _case_label(correlation: str) -> str:
    try:
        return case_id_for(correlation)
    except ValueError:
        return "not_in_capture"


def _latest_hold(notes: list[dict[str, Any]]) -> tuple[str, str, str] | None:
    """The newest note that starts with a known hold code, or none."""
    found: tuple[str, str, str, str] | None = None
    for row in notes:
        text = str(row.get("value") or "").strip()
        reason = _reason(text)
        if not reason:
            continue
        moment = str(row.get("sys_created_on") or "")[:19]
        if found is None or moment >= found[0]:
            found = (moment, reason, text, moment)
    if found is None:
        return None
    return found[1], found[2], found[3]


def _reason(text: str) -> str:
    first = text.splitlines()[0].strip() if text else ""
    prefix = "Hold "
    if not first.startswith(prefix):
        return ""
    token = first[len(prefix) :].split(".", 1)[0].strip()
    if token in HOLDS:
        return token
    return ""


def _assert_agent(row: dict[str, Any], service_ids: set[str]) -> None:
    assigned = _ref(row.get("assigned_to"))
    if not assigned or assigned in service_ids:
        return
    raise WorldError("held case is assigned to a person")


def _service_ids(reader: Any) -> set[str]:
    found: set[str] = set()
    for name in _SERVICE_USERS:
        try:
            rows = reader.get_table(
                "sys_user",
                query=f"user_name={name}",
                fields=["sys_id", "user_name"],
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("service user", exc) from None
        matched = [row for row in rows if str(row.get("user_name") or "") == name]
        if len(matched) != 1:
            raise WorldError(f"service user rows={len(matched)}")
        found.add(str(matched[0].get("sys_id") or ""))
    return found


def _change_number(reader: Any, change_id: str) -> str:
    if len(change_id) != 32:
        return "none"
    try:
        row = reader.get_record(
            "change_request",
            change_id,
            fields=["number"],
        )
    except ServiceNowError as exc:
        raise http_failure("held change", exc) from None
    return str(row.get("number") or "none")


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")
