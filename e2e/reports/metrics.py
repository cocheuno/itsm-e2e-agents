"""Measured metrics from one population of rows.

A duration is a mean of hours on one clock. Mixed clocks are not measurable
and produce no number. The first incident of a problem is the earliest
incident linked by parent or by a history line. The incident a failed change
opens is not that incident. Count metrics and simulated-clock durations fail
the report when they differ from the scenario script. Platform durations are
reported with no expected value. The formulas here do not import the script's
formulas.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from e2e.counts import ARTICLES, CHANGES, INCIDENTS, PROBLEMS
from e2e.data.rounding import round_metric
from e2e.data.world import MARKER
from e2e.instance import open_client
from e2e.reports.held import _latest_hold
from e2e.reports.read import rows
from e2e.scenario_records import THREAD_ID
from e2e.settings import Settings

_FMT = "%Y-%m-%d %H:%M:%S"
_CONFIRMED = re.compile(r"Decision confirmed\. Mechanism ([a-z0-9_]+)\.")
_SIGNAL = re.compile(r"^Signal [abcd]: (\S+)\.$")
_THREAD_HEX = re.compile(r"^SYN-E2E-E2E-([0-9a-f]{8})-CHG-[1-9][0-9]*$")
_PROBLEM_HEX = re.compile(rf"^{re.escape(MARKER)}PRB-([0-9a-f]{{8}})[0-9a-f]{{8}}$")
_DURATIONS = (
    "time_to_restore",
    "time_first_incident_to_problem",
    "time_to_known_error",
    "time_problem_to_change",
    "time_to_permanent_fix",
)
_COUNTS = (
    "recurrence_rate",
    "detection_precision",
    "detection_recall",
    "root_cause_accuracy",
    "auto_approval_rate",
    "auto_approved_failed_rate",
    "held_cases_by_reason",
)
_KEYS = _DURATIONS + _COUNTS
_DECIDED = {"approved", "rejected", "held"}
_AUTHORITY = "syn.svc.change_authority"
_CLOSED = {"6", "7"}


def report_metrics(settings: Settings, source: str | None = None) -> int:
    """Print measured and expected values. Return 1 when a compared value differs."""
    if source:
        from e2e.data.script_metrics import labels_for, run_expected
        from e2e.reports.metric_capture import display_path, load_capture

        records, names = load_capture(source)
        records["labels"] = labels_for(names)
        expected = run_expected(names)
        print(f"population=metrics file {display_path(source)}")
    else:
        from e2e.data.script_metrics import seed_expected

        records = read_population(settings)
        expected = seed_expected()
        print("population=records still in ServiceNow")
    print("duration unit=hours")
    measured = measure_records(records)
    bad = failures(measured, expected)
    for key in _KEYS:
        measured_text = format_value(measured[key])
        expected_text = _expected_text(key, expected[key])
        print(f"{key} measured={measured_text} expected={expected_text}")
    if bad:
        print("metrics differ: " + ", ".join(bad))
        return 1
    print("metrics agree")
    return 0


def failures(measured: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    """Keys whose compared values differ. Platform and not-measurable values do not."""
    bad = []
    for key in _KEYS:
        if key in _DURATIONS:
            differs = _duration_fails(measured.get(key), expected.get(key))
        else:
            differs = _count_fails(measured.get(key), expected.get(key))
        if differs:
            bad.append(key)
    return bad


def format_value(value: object) -> str:
    """Render one metric. A not-measurable value prints no number."""
    if isinstance(value, dict) and "status" in value:
        return _format_clock(value)
    if value is None:
        return ""
    if isinstance(value, dict):
        return ",".join(f"{key}={value[key]}" for key in sorted(value))
    return str(value)


def measure_records(records: dict[str, Any]) -> dict[str, Any]:
    """Metrics for one set of already-read rows. This does not call ServiceNow."""
    incidents = list(records.get("incidents") or [])
    problems = list(records.get("problems") or [])
    articles = list(records.get("articles") or [])
    changes = list(records.get("changes") or [])
    labels = list(records.get("labels") or [])
    decisions = [
        row
        for row in records.get("decisions") or []
        if row.get("outcome") in _DECIDED
    ]
    detected = _detected(problems)
    precision, recall = _detection(detected, labels)
    approved = [row for row in decisions if row.get("outcome") == "approved"]
    closed = [row for row in approved if row.get("closed")]
    return {
        "time_to_restore": _restore(incidents),
        "time_first_incident_to_problem": _problem_span(problems, incidents),
        "time_to_known_error": _article_span(problems, articles),
        "time_problem_to_change": _change_span(problems, changes),
        "time_to_permanent_fix": _fix_span(problems, incidents, changes),
        "recurrence_rate": _recurrence(incidents, changes),
        "detection_precision": precision,
        "detection_recall": recall,
        "root_cause_accuracy": _accuracy(problems, labels),
        "auto_approval_rate": _share(approved, decisions),
        "auto_approved_failed_rate": _failed(closed),
        "held_cases_by_reason": _held(problems),
    }


def read_population(settings: Settings) -> dict[str, Any]:
    """Runtime users only. The dictionary cache is not primed from here."""
    seeded = _seeded_correlations()
    with (
        open_client(settings, settings.sn_incident_user, settings.sn_incident_password) as incident,
        open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as problem,
        open_client(
            settings, settings.sn_authority_user, settings.sn_authority_password
        ) as authority,
        open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as change,
    ):
        incident_rows = rows(
            incident,
            "incident",
            INCIDENTS,
            _INCIDENT_FIELDS,
            limit=200,
        )
        caused = rows(
            incident,
            "incident",
            "correlation_idSTARTSWITHSYN-E2E-E2E-",
            _INCIDENT_FIELDS,
            limit=40,
        )
        problem_rows = rows(
            problem,
            "problem",
            PROBLEMS,
            [
                "sys_id",
                "number",
                "state",
                "rfc",
                "cmdb_ci",
                "sys_created_on",
                "correlation_id",
            ],
            limit=50,
        )
        article_rows = rows(
            problem,
            "kb_knowledge",
            ARTICLES,
            ["number", "source", "sys_created_on", "workflow_state"],
            limit=50,
        )
        change_rows = rows(
            change,
            "change_request",
            CHANGES,
            [
                "sys_id",
                "number",
                "state",
                "close_code",
                "closed_at",
                "end_date",
                "sys_created_on",
                "cmdb_ci",
                "correlation_id",
            ],
            limit=40,
        )
        names = _names(incident, incident_rows, caused, problem_rows, change_rows)
        changes = _changes(change_rows, problem_rows, names)
        incidents = _incidents(incident_rows + caused, problem_rows, changes, names, seeded)
        problems = _problems(problem_rows, changes, names, authority)
        return {
            "incidents": incidents,
            "problems": problems,
            "articles": _articles(article_rows, problem_rows),
            "changes": changes,
            "decisions": decisions_for(change, changes, problems),
        }


_INCIDENT_FIELDS = [
    "sys_id",
    "number",
    "state",
    "opened_at",
    "resolved_at",
    "cmdb_ci",
    "parent",
    "u_caused_by",
    "correlation_id",
]


def decisions_for(
    client: Any, changes: list[dict[str, Any]], problems: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Authority approval rows, else a hold joined by the case hex."""
    ids = [str(row.get("id") or "") for row in changes if len(str(row.get("id") or "")) == 32]
    approval_rows: list[dict[str, Any]] = []
    if ids:
        approval_rows = rows(
            client,
            "sysapproval_approver",
            "sysapprovalIN" + ",".join(ids),
            ["sysapproval", "state", "approver", "sys_updated_by"],
            limit=80,
        )
    users = _user_names(client, [_ref(row.get("approver")) for row in approval_rows])
    return outcomes_from(changes, problems, approval_rows, users)


def outcomes_from(
    changes: list[dict[str, Any]],
    problems: list[dict[str, Any]],
    approval_rows: list[dict[str, Any]],
    user_names: dict[str, str],
) -> list[dict[str, Any]]:
    """One decision per change that was approved, rejected, or held.

    An approved change stays approved when the problem is later held. A later
    change on that problem is held by the shared 8 hex, not by ``rfc``.
    """
    by_change: dict[str, str] = {}
    for row in approval_rows:
        name = user_names.get(_ref(row.get("approver"))) or str(row.get("sys_updated_by") or "")
        if name != _AUTHORITY:
            continue
        change_id = _ref(row.get("sysapproval"))
        state = str(row.get("state") or "")
        if state == "approved":
            by_change[change_id] = "approved"
        elif state == "rejected" and by_change.get(change_id) != "approved":
            by_change[change_id] = "rejected"
    held_numbers, held_hexes = _held_joins(problems)
    decided = []
    for change in changes:
        change_id = str(change.get("id") or "")
        outcome = by_change.get(change_id, "")
        if not outcome:
            hex8 = _hex8(str(change.get("correlation") or ""))
            number = str(change.get("number") or "")
            if number in held_numbers or (hex8 and hex8 in held_hexes):
                outcome = "held"
        if not outcome:
            continue
        decided.append(
            {
                "number": str(change.get("number") or ""),
                "outcome": outcome,
                "closed": str(change.get("state") or "") == "3" or bool(change.get("closed_at")),
                "close_code": str(change.get("close_code") or ""),
            }
        )
    return decided


def _duration_fails(measured: object, expected: object) -> bool:
    if not isinstance(expected, dict):
        return False
    if expected.get("status") != "number" or expected.get("clock") != "simulated":
        return False
    if not isinstance(measured, dict):
        return True
    if measured.get("status") != "number" or measured.get("clock") != "simulated":
        return True
    return measured.get("value") != expected.get("value")


def _count_fails(measured: object, expected: object) -> bool:
    if isinstance(measured, dict) and measured.get("status") == "not_measurable":
        return False
    return measured != expected


def _expected_text(key: str, expected: object) -> str:
    if key in _DURATIONS and isinstance(expected, dict) and expected.get("status") == "platform":
        reason = str(expected.get("reason") or "platform clock")
        return f"none ({reason})"
    return format_value(expected)


def _format_clock(value: dict[str, Any]) -> str:
    status = str(value.get("status") or "")
    clock = str(value.get("clock") or "")
    reason = str(value.get("reason") or "")
    if status != "number":
        parts = [f"status={status}"]
        if clock:
            parts.append(f"clock={clock}")
        if reason:
            parts.append(f"reason={reason}")
        return " ".join(parts)
    text = f"{value.get('value')} hours"
    if clock:
        text = f"{text} clock={clock}"
    if reason:
        text = f"{text} reason={reason}"
    return text


def _share(chosen: list[dict[str, Any]], population: list[dict[str, Any]]) -> float | None:
    if not population:
        return None
    return round_metric(len(chosen) / len(population))


def _failed(closed: list[dict[str, Any]]) -> float | None:
    if not closed:
        return None
    bad = sum(1 for row in closed if row.get("close_code") == "unsuccessful")
    return round_metric(bad / len(closed))


def _moment(value: object) -> datetime | None:
    text = str(value or "").strip()[:19]
    if len(text) != 19:
        return None
    try:
        return datetime.strptime(text, _FMT)
    except ValueError:
        return None


def _hours(start: object, end: object) -> float | None:
    opened = _moment(start)
    closed = _moment(end)
    if opened is None or closed is None:
        return None
    return (closed - opened).total_seconds() / 3600


def _one_pair(
    start: object,
    start_clock: object,
    end: object,
    end_clock: object,
    start_name: str,
    end_name: str,
) -> tuple[tuple[str, float] | None, str]:
    """One duration. Different clocks are not subtracted."""
    left = str(start_clock or "")
    right = str(end_clock or "")
    if not left or not right:
        return None, ""
    if left != right:
        reason = f"{start_name} is the {left} clock and {end_name} is the {right} clock"
        return None, reason
    span = _hours(start, end)
    if span is None:
        return None, ""
    return (left, span), ""


def _summarize(pairs: list[tuple[str, float]], mixed_reason: str) -> dict[str, Any]:
    if not pairs and not mixed_reason:
        return {"status": "empty", "clock": "", "value": None, "reason": ""}
    clocks = {clock for clock, _span in pairs}
    if len(clocks) > 1:
        return {
            "status": "not_measurable",
            "clock": "mixed",
            "value": None,
            "reason": "the pairs are not on one clock",
        }
    if not pairs:
        return {
            "status": "not_measurable",
            "clock": "mixed",
            "value": None,
            "reason": mixed_reason,
        }
    clock = next(iter(clocks))
    value = round_metric(sum(span for _clock, span in pairs) / len(pairs))
    return {"status": "number", "clock": clock, "value": value, "reason": mixed_reason}


def _restore(incidents: list[dict[str, Any]]) -> dict[str, Any]:
    pairs: list[tuple[str, float]] = []
    mixed = ""
    for row in incidents:
        if str(row.get("state") or "") not in _CLOSED:
            continue
        pair, reason = _one_pair(
            row.get("opened_at"),
            row.get("opened_clock"),
            row.get("resolved_at"),
            row.get("resolved_clock"),
            "opened_at",
            "resolved_at",
        )
        if reason:
            mixed = reason
        elif pair is not None:
            pairs.append(pair)
    return _summarize(pairs, mixed)


def _history_keys(problem: dict[str, Any]) -> set[str]:
    """Incident numbers and correlation ids named by E2E-HISTORY lines."""
    keys: set[str] = set()
    for item in problem.get("notes") or []:
        for line in str(item).splitlines():
            stripped = line.strip()
            if not stripped.startswith("E2E-HISTORY "):
                continue
            parts = stripped.split()
            keys.update(part for part in parts[1:3] if part)
    return keys


def _linked(number: str, named: set[str], row: dict[str, Any]) -> bool:
    parent = str(row.get("parent") or "")
    incident = str(row.get("number") or "")
    correlation = str(row.get("correlation") or "")
    if number and parent == number:
        return True
    if incident and incident in named:
        return True
    return bool(correlation and correlation in named)


def _first_incident(
    problem: dict[str, Any], incidents: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, bool]:
    """Earliest linked incident, and whether a deployment incident was set aside.

    A failed change opens a deployment incident after the problem exists.
    That incident is parent-linked and it is not the first incident.
    """
    number = str(problem.get("number") or "")
    named = _history_keys(problem)
    chosen: list[dict[str, Any]] = []
    saw_deployment = False
    for row in incidents:
        if not _linked(number, named, row):
            continue
        if THREAD_ID.fullmatch(str(row.get("correlation") or "")):
            saw_deployment = True
            continue
        chosen.append(row)
    return _earliest(chosen), saw_deployment


def _earliest(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    kept = []
    for row in rows:
        moment = _moment(row.get("opened_at"))
        if moment is not None:
            kept.append((moment, row))
    if not kept:
        return None
    kept.sort(key=lambda item: item[0])
    return kept[0][1]


def _problem_span(
    problems: list[dict[str, Any]], incidents: list[dict[str, Any]]
) -> dict[str, Any]:
    pairs: list[tuple[str, float]] = []
    mixed = ""
    for problem in problems:
        earliest, saw_deployment = _first_incident(problem, incidents)
        if earliest is None:
            if saw_deployment and not mixed:
                mixed = "a deployment incident is not the first incident of the problem"
            continue
        pair, reason = _one_pair(
            earliest.get("opened_at"),
            earliest.get("opened_clock"),
            problem.get("created_at"),
            problem.get("created_clock"),
            "opened_at",
            "sys_created_on",
        )
        if reason:
            mixed = reason
        elif pair is not None:
            pairs.append(pair)
    return _summarize(pairs, mixed)


def _article_span(
    problems: list[dict[str, Any]], articles: list[dict[str, Any]]
) -> dict[str, Any]:
    by_number = {str(row.get("number") or ""): row for row in problems}
    pairs: list[tuple[str, float]] = []
    mixed = ""
    for article in articles:
        problem = by_number.get(str(article.get("problem") or ""))
        if problem is None:
            continue
        pair, reason = _one_pair(
            problem.get("created_at"),
            problem.get("created_clock"),
            article.get("created_at"),
            article.get("created_clock"),
            "sys_created_on",
            "sys_created_on",
        )
        if reason:
            mixed = reason
        elif pair is not None:
            pairs.append(pair)
    return _summarize(pairs, mixed)


def _change_span(
    problems: list[dict[str, Any]], changes: list[dict[str, Any]]
) -> dict[str, Any]:
    by_number = {str(row.get("number") or ""): row for row in problems}
    pairs: list[tuple[str, float]] = []
    mixed = ""
    for change in changes:
        problem = by_number.get(str(change.get("problem") or ""))
        if problem is None:
            continue
        pair, reason = _one_pair(
            problem.get("created_at"),
            problem.get("created_clock"),
            change.get("created_at"),
            change.get("created_clock"),
            "sys_created_on",
            "sys_created_on",
        )
        if reason:
            mixed = reason
        elif pair is not None:
            pairs.append(pair)
    return _summarize(pairs, mixed)


def _fix_span(
    problems: list[dict[str, Any]],
    incidents: list[dict[str, Any]],
    changes: list[dict[str, Any]],
) -> dict[str, Any]:
    by_number = {str(row.get("number") or ""): row for row in problems}
    pairs: list[tuple[str, float]] = []
    mixed = ""
    for change in changes:
        if str(change.get("state") or "") != "3" or change.get("close_code") != "successful":
            continue
        problem = by_number.get(str(change.get("problem") or ""))
        if problem is None:
            continue
        earliest, saw_deployment = _first_incident(problem, incidents)
        if earliest is None:
            if saw_deployment and not mixed:
                mixed = "a deployment incident is not the first incident of the problem"
            continue
        pair, reason = _one_pair(
            earliest.get("opened_at"),
            earliest.get("opened_clock"),
            change.get("closed_at"),
            change.get("closed_clock"),
            "opened_at",
            "closed_at",
        )
        if reason:
            mixed = reason
        elif pair is not None:
            pairs.append(pair)
    return _summarize(pairs, mixed)


def _recurrence(
    incidents: list[dict[str, Any]], changes: list[dict[str, Any]]
) -> float | dict[str, Any] | None:
    successful = []
    for change in changes:
        if str(change.get("state") or "") != "3" or change.get("close_code") != "successful":
            continue
        if _moment(change.get("end_date")) is None:
            continue
        successful.append(change)
    if not successful:
        return None
    counted = 0
    for change in successful:
        end = _moment(change.get("end_date"))
        end_clock = str(change.get("end_clock") or "simulated")
        number = str(change.get("number") or "")
        ci = str(change.get("ci") or "")
        for incident in incidents:
            if str(incident.get("ci") or "") != ci:
                continue
            if number and str(incident.get("caused_by") or "") == number:
                continue
            opened_clock = str(incident.get("opened_clock") or "")
            if opened_clock and opened_clock != end_clock:
                return {
                    "status": "not_measurable",
                    "clock": "mixed",
                    "value": None,
                    "reason": (
                        f"opened_at is the {opened_clock} clock and "
                        f"end_date is the {end_clock} clock"
                    ),
                }
            opened = _moment(incident.get("opened_at"))
            if end is not None and opened is not None and opened > end:
                counted += 1
    return round_metric(counted / len(successful))


def _mechanism(notes: list[str]) -> str:
    for text in notes:
        for line in str(text).splitlines():
            found = _CONFIRMED.match(line.strip())
            if found:
                return found.group(1)
    return ""


def _detected(problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found = []
    for problem in problems:
        notes = [str(item) for item in problem.get("notes") or []]
        if not any(_SIGNAL.match(line.strip()) for text in notes for line in text.splitlines()):
            continue
        mechanism = _mechanism(notes)
        if not mechanism:
            mechanism = _signal_mechanism(notes)
        found.append(
            {
                "scenario": str(problem.get("scenario") or ""),
                "ci": str(problem.get("ci") or ""),
                "mechanism": mechanism,
            }
        )
    return found


def _signal_mechanism(notes: list[str]) -> str:
    named = []
    for text in notes:
        for line in text.splitlines():
            found = _SIGNAL.match(line.strip())
            if found and found.group(1) not in {"none", "True", "False"}:
                named.append(found.group(1))
    if len(set(named)) == 1:
        return named[0]
    return ""


def _detection(
    detected: list[dict[str, Any]], labels: list[dict[str, Any]]
) -> tuple[float | None, float | None]:
    planted = [row for row in labels if row.get("planted") and row.get("mechanism")]
    if not detected:
        precision = None
    else:
        hits = sum(1 for row in detected if _same_mechanism(row, planted))
        precision = round_metric(hits / len(detected))
    planted_rows = [row for row in labels if row.get("planted")]
    if not planted_rows:
        recall = None
    else:
        found = sum(1 for row in planted_rows if _same_case(row, detected))
        recall = round_metric(found / len(planted_rows))
    return precision, recall


def _same_mechanism(row: dict[str, Any], labels: list[dict[str, Any]]) -> bool:
    ci = str(row.get("ci") or "")
    mechanism = str(row.get("mechanism") or "")
    scenario = str(row.get("scenario") or "")
    if not ci or not mechanism:
        return False
    return any(
        str(label.get("scenario") or "") == scenario
        and str(label.get("ci") or "") == ci
        and str(label.get("mechanism") or "") == mechanism
        for label in labels
    )


def _same_case(label: dict[str, Any], detected: list[dict[str, Any]]) -> bool:
    scenario = str(label.get("scenario") or "")
    ci = str(label.get("ci") or "")
    if not ci:
        return False
    return any(
        str(row.get("scenario") or "") == scenario and str(row.get("ci") or "") == ci
        for row in detected
    )


def _accuracy(problems: list[dict[str, Any]], labels: list[dict[str, Any]]) -> float | None:
    confirmed = []
    for problem in problems:
        mechanism = _mechanism([str(item) for item in problem.get("notes") or []])
        if not mechanism:
            continue
        confirmed.append(
            {
                "scenario": str(problem.get("scenario") or ""),
                "ci": str(problem.get("ci") or ""),
                "mechanism": mechanism,
            }
        )
    if not confirmed:
        return None
    planted = [row for row in labels if row.get("planted") and row.get("mechanism")]
    hits = sum(1 for row in confirmed if _same_mechanism(row, planted))
    return round_metric(hits / len(confirmed))


def _held(problems: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for problem in problems:
        if str(problem.get("state") or "") == "107":
            continue
        chosen = _latest_hold(_note_dicts(problem))
        if chosen is None:
            continue
        counts[chosen[0]] = counts.get(chosen[0], 0) + 1
    return counts


def _note_dicts(problem: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"value": str(text), "sys_created_on": str(moment)}
        for text, moment in problem.get("note_rows") or []
    ]


def _held_joins(problems: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    numbers: set[str] = set()
    hexes: set[str] = set()
    for problem in problems:
        if str(problem.get("state") or "") == "107":
            continue
        if _latest_hold(_note_dicts(problem)) is None:
            continue
        number = str(problem.get("change") or "")
        if number:
            numbers.add(number)
        hex8 = _hex8(str(problem.get("correlation") or ""))
        if hex8:
            hexes.add(hex8)
    return numbers, hexes


def _hex8(correlation: str) -> str:
    thread = _THREAD_HEX.fullmatch(correlation)
    if thread:
        return thread.group(1)
    problem = _PROBLEM_HEX.fullmatch(correlation)
    if problem:
        return problem.group(1)
    return ""


def _seeded_correlations() -> set[str]:
    from e2e.data.fixtures import seeded_incidents

    return {str(row["correlation_id"]) for row in seeded_incidents()}


def _incident_clocks(correlation: str, seeded: set[str]) -> tuple[str, str]:
    if correlation in seeded:
        return "simulated", "simulated"
    if THREAD_ID.fullmatch(correlation):
        return "platform", "platform"
    return "simulated", "platform"


def _names(client: Any, *groups: list[dict[str, Any]]) -> dict[str, str]:
    ids = set()
    for group in groups:
        for row in group:
            ref = _ref(row.get("cmdb_ci"))
            if len(ref) == 32:
                ids.add(ref)
    if not ids:
        return {}
    found = rows(
        client,
        "cmdb_ci",
        "sys_idIN" + ",".join(sorted(ids)),
        ["sys_id", "name"],
        limit=len(ids),
    )
    return {str(row.get("sys_id") or ""): str(row.get("name") or "") for row in found}


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")


def _changes(
    change_rows: list[dict[str, Any]],
    problem_rows: list[dict[str, Any]],
    names: dict[str, str],
) -> list[dict[str, Any]]:
    problem_for = {_ref(row.get("rfc")): str(row.get("number") or "") for row in problem_rows}
    built = []
    for row in change_rows:
        built.append(
            {
                "number": str(row.get("number") or ""),
                "state": str(row.get("state") or ""),
                "close_code": str(row.get("close_code") or ""),
                "closed_at": str(row.get("closed_at") or "")[:19],
                "end_date": str(row.get("end_date") or "")[:19],
                "created_at": str(row.get("sys_created_on") or "")[:19],
                "ci": names.get(_ref(row.get("cmdb_ci")), ""),
                "problem": problem_for.get(str(row.get("sys_id") or ""), ""),
                "id": str(row.get("sys_id") or ""),
                "correlation": str(row.get("correlation_id") or ""),
                "created_clock": "platform",
                "closed_clock": "platform",
                "end_clock": "simulated",
            }
        )
    return built


def _incidents(
    incident_rows: list[dict[str, Any]],
    problem_rows: list[dict[str, Any]],
    changes: list[dict[str, Any]],
    names: dict[str, str],
    seeded: set[str],
) -> list[dict[str, Any]]:
    parents = {str(row.get("sys_id") or ""): str(row.get("number") or "") for row in problem_rows}
    caused = {str(row.get("id") or ""): str(row.get("number") or "") for row in changes}
    seen: set[str] = set()
    built = []
    for row in incident_rows:
        number = str(row.get("number") or "")
        if not number or number in seen:
            continue
        seen.add(number)
        correlation = str(row.get("correlation_id") or "")
        opened_clock, resolved_clock = _incident_clocks(correlation, seeded)
        built.append(
            {
                "number": number,
                "state": str(row.get("state") or ""),
                "opened_at": str(row.get("opened_at") or "")[:19],
                "resolved_at": str(row.get("resolved_at") or "")[:19],
                "ci": names.get(_ref(row.get("cmdb_ci")), ""),
                "parent": parents.get(_ref(row.get("parent")), ""),
                "caused_by": caused.get(_ref(row.get("u_caused_by")), ""),
                "correlation": correlation,
                "opened_clock": opened_clock,
                "resolved_clock": resolved_clock,
            }
        )
    return built


def _problems(
    problem_rows: list[dict[str, Any]],
    changes: list[dict[str, Any]],
    names: dict[str, str],
    authority: Any,
) -> list[dict[str, Any]]:
    change_for = {str(row.get("id") or ""): str(row.get("number") or "") for row in changes}
    built = []
    for row in problem_rows:
        problem_id = str(row.get("sys_id") or "")
        note_rows = rows(
            authority,
            "sys_journal_field",
            f"name=problem^element=work_notes^element_id={problem_id}",
            ["value", "sys_created_on"],
            limit=80,
        )
        texts = [str(item.get("value") or "") for item in note_rows]
        pairs = [
            (str(item.get("value") or ""), str(item.get("sys_created_on") or "")[:19])
            for item in note_rows
        ]
        built.append(
            {
                "number": str(row.get("number") or ""),
                "state": str(row.get("state") or ""),
                "created_at": str(row.get("sys_created_on") or "")[:19],
                "ci": names.get(_ref(row.get("cmdb_ci")), ""),
                "change": change_for.get(_ref(row.get("rfc")), ""),
                "correlation": str(row.get("correlation_id") or ""),
                "created_clock": "platform",
                "notes": texts,
                "note_rows": pairs,
            }
        )
    return built


def _articles(
    article_rows: list[dict[str, Any]], problem_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    numbers = {str(row.get("sys_id") or ""): str(row.get("number") or "") for row in problem_rows}
    built = []
    for row in article_rows:
        if str(row.get("workflow_state") or "") != "published":
            continue
        problem = numbers.get(_ref(row.get("source")), "")
        if not problem:
            continue
        built.append(
            {
                "problem": problem,
                "created_at": str(row.get("sys_created_on") or "")[:19],
                "created_clock": "platform",
            }
        )
    return built


def _user_names(client: Any, user_ids: list[str]) -> dict[str, str]:
    usable = sorted({item for item in user_ids if len(item) == 32})
    if not usable:
        return {}
    found = rows(
        client,
        "sys_user",
        "sys_idIN" + ",".join(usable),
        ["sys_id", "user_name"],
        limit=len(usable),
    )
    return {str(row.get("sys_id") or ""): str(row.get("user_name") or "") for row in found}
