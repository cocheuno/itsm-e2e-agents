"""Export one case for the classroom viewer.

One event per step that has evidence. ServiceNow supplies the value when a
log disagrees, and the difference is listed. A step with no evidence is left
out. Incident text is copied as plain text. User sys_ids and the instance URL
are not written.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from e2e.case_graph import case_id_for
from e2e.counts import ARTICLES, CHANGES, INCIDENTS, PROBLEMS
from e2e.data.fixtures import seeded_incidents
from e2e.data.ground_truth import problem_key
from e2e.errors import WorldError
from e2e.instance import open_client
from e2e.paths import repo_root
from e2e.reports.case_format import validate_case
from e2e.reports.read import rows
from e2e.scenario_records import THREAD_ID
from e2e.settings import Settings

_SCENARIO = re.compile(r"^E\d{2}(-[a-z0-9]+)?$")
_SYS_ID = re.compile(r"\b[0-9a-f]{32}\b")
_URL = re.compile(r"https?://\S*service-now\.com\S*", re.IGNORECASE)
_SIGNAL = re.compile(r"^Signal ([abcd]): (\S+)\.$")
_CONFIRMED = re.compile(r"^Decision confirmed\. Mechanism ([a-z0-9_]+)\.$")
_CRITERIA = (
    ("linked_problem", "Linked problem"),
    ("catalog_plans", "Catalog plans"),
    ("risk_impact", "Risk and impact"),
    ("plan_quality", "Plan quality"),
    ("conflict_freeze_lead", "Conflict, freeze, and lead time"),
    ("open_priority", "Open priority 1 or 2"),
    ("autonomy_limits", "Autonomy limits"),
    ("kill_switch_breaker", "Kill switch and breaker"),
)
_CRITERION_LABEL = dict(_CRITERIA)
_SIGNALS = (
    ("a", "Incident text"),
    ("b", "Opening schedule"),
    ("c", "A change followed by more incidents"),
    ("d", "Incident rate"),
)
_TOOLS = {
    "resolve_incident": "The incident is restored",
    "restore_service": "The service is restored",
    "classify_incident": "The incident is classified",
    "record_triage": "The incident is triaged",
    "apply_known_error": "A known error is applied",
    "assign_incident": "The incident is assigned",
    "add_comment": "A comment is added",
    "find_similar_incidents": "Similar incidents are read",
    "lookup_ci": "The CI is read",
    "search_kb": "The knowledge base is read",
}
_export_dir: str | None = None


def set_export_dir(folder: str | None) -> None:
    """Turn the scenario-run export on or off. None leaves the hook idle."""
    global _export_dir
    _export_dir = folder


def export_if_requested(settings: Settings, scenario: str) -> None:
    """Export when a scenario run asked for it. Otherwise do nothing."""
    if not _export_dir:
        return
    export_scenario(settings, scenario, _export_dir)


def note_export_failure(exc: BaseException) -> None:
    """Print an export failure and leave the scenario's own error in place."""
    if isinstance(exc, WorldError):
        print(f"case export failed {exc}")
        return
    print(f"case export failed {type(exc).__name__}")


def export_scenario(settings: Settings, scenario: str, folder: str) -> Path:
    """Write one case file. The read uses runtime users only."""
    if not _SCENARIO.fullmatch(scenario):
        raise WorldError("case must be a scenario name")
    payload = build_case(_bundle(settings, scenario))
    errors = validate_case(payload)
    if errors:
        raise WorldError(f"case file {errors[0]}")
    target_dir = _folder(folder)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{scenario}.json"
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"case file={scenario}.json events={len(payload['events'])}")
    return target


def build_case(bundle: dict[str, Any]) -> dict[str, Any]:
    """Turn already-read evidence into a viewer file. This does not call ServiceNow."""
    scenario = str(bundle.get("scenario") or "")
    discrepancies = [str(item) for item in bundle.get("discrepancies") or [] if str(item)]
    partials = _partials(bundle, discrepancies)
    events = _finish(partials)
    return {
        "case_id": scenario,
        "title": scenario,
        "discrepancies": discrepancies,
        "events": events,
    }


def _partials(bundle: dict[str, Any], discrepancies: list[str]) -> list[dict[str, Any]]:
    partials: list[dict[str, Any]] = []
    seq = 0

    def add(partial: dict[str, Any]) -> None:
        nonlocal seq
        partial["seq"] = seq
        seq += 1
        partials.append(partial)

    for incident in bundle.get("incidents") or []:
        add(_incident_event(incident))
    history = bundle.get("history") or {}
    if history.get("numbers"):
        add(_history_event(history))
    for row in bundle.get("incident_audit") or []:
        add(_incident_audit_event(row))
    for problem in bundle.get("problems") or []:
        add(_problem_event(problem))
    notes = list(bundle.get("notes") or [])
    signal_notes = [note for note in notes if _is_signal(str(note.get("value") or ""))]
    signal_ids = {id(note) for note in signal_notes}
    hold_notes = [
        note
        for note in notes
        if _hold_code(str(note.get("value") or "")) and id(note) not in signal_ids
    ]
    confirmed = _confirmed_mechanism(signal_notes)
    for row in bundle.get("change_audit") or []:
        if str(row.get("action") or "") == "propose":
            add(_proposal_event(row, confirmed, discrepancies))
    for note in signal_notes:
        add(_cause_event(note))
    for article in bundle.get("articles") or []:
        add(_article_event(article))
    for change in bundle.get("changes") or []:
        add(_change_event(change))
    approval_events, consumed = _approval_events(bundle, hold_notes, discrepancies)
    for partial in approval_events:
        add(partial)
    for note in hold_notes:
        if id(note) in consumed:
            continue
        add(_hold_event(note))
    for row in bundle.get("change_audit") or []:
        action = str(row.get("action") or "")
        outcome = str(row.get("outcome") or "")
        if action == "propose" or outcome in {"approved", "rejected", "hold"}:
            continue
        add(_audit_action(row))
    _attach_incident_text(partials)
    return partials


def _attach_incident_text(partials: list[dict[str, Any]]) -> None:
    """Put the stored incident text on the incident step that read it.

    The arrival stays a world event. When no incident step exists, the text
    stays on that world event so it is not dropped.
    """
    readers: dict[str, dict[str, Any]] = {}
    for item in partials:
        if item.get("lane") != "incident":
            continue
        for entry in item.get("inputs") or []:
            if entry.get("label") == "Incident":
                readers.setdefault(str(entry.get("value") or ""), item)
    for item in partials:
        if item.get("kind") != "world":
            continue
        number = ""
        text = []
        kept = []
        for entry in item.get("inputs") or []:
            if entry.get("keep"):
                text.append(entry)
            else:
                kept.append(entry)
        for entry in item.get("outputs") or []:
            if entry.get("label") == "Incident":
                number = str(entry.get("value") or "")
        reader = readers.get(number)
        if not reader or not text:
            continue
        reader["inputs"] = list(reader.get("inputs") or []) + text
        item["inputs"] = kept


def _incident_event(incident: dict[str, Any]) -> dict[str, Any]:
    kind = str(incident.get("kind") or "arrival")
    title = "A deployment opens an incident" if kind == "deployment" else "An incident arrives"
    inputs = _text_inputs(incident)
    if incident.get("ci"):
        inputs.insert(0, _item("CI", str(incident["ci"]), "servicenow"))
    return _step(
        when=str(incident.get("opened_at") or incident.get("when") or ""),
        rank=1 if kind == "deployment" else 0,
        lane="world",
        kind="world",
        title=title,
        user=str(incident.get("user") or ""),
        inputs=inputs,
        outputs=[_item("Incident", str(incident.get("number") or ""), "servicenow")],
        link=f"incident:{incident.get('number') or ''}",
    )


def _text_inputs(incident: dict[str, Any]) -> list[dict[str, Any]]:
    inputs = []
    if incident.get("short_description"):
        inputs.append(
            _item("Short description", str(incident["short_description"]), "servicenow", keep=True)
        )
    if incident.get("description"):
        inputs.append(_item("Description", str(incident["description"]), "servicenow", keep=True))
    return inputs


def _history_event(history: dict[str, Any]) -> dict[str, Any]:
    numbers = ", ".join(str(item) for item in history.get("numbers") or [])
    return _step(
        when=str(history.get("when") or ""),
        rank=0,
        lane="world",
        kind="world",
        title="Earlier incidents are already on record",
        user=str(history.get("user") or ""),
        inputs=[_item("Incidents", numbers, "servicenow")],
        outputs=[],
        link="history",
    )


def _incident_audit_event(row: dict[str, Any]) -> dict[str, Any]:
    tool = str(row.get("tool") or "")
    outcome = str(row.get("outcome") or "")
    refused = outcome == "refused" or outcome.startswith("proposed ")
    title = "A write was refused" if refused else _TOOLS.get(tool, _plain(tool or "incident step"))
    inputs = []
    if row.get("ticket"):
        inputs.append(_item("Incident", str(row["ticket"]), "servicenow"))
    outputs = []
    if row.get("reasoning"):
        outputs.append(_item("Reason", str(row["reasoning"]), "code"))
    return _step(
        when="",
        rank=2,
        lane="incident",
        kind="refusal" if refused else "action",
        title=title,
        user="",
        inputs=inputs,
        outputs=outputs,
        link=f"audit:{row.get('ticket') or ''}:{tool}",
        handoff=f"incident:{row.get('ticket') or ''}",
    )


def _problem_event(problem: dict[str, Any]) -> dict[str, Any]:
    return _step(
        when=str(problem.get("when") or ""),
        rank=3,
        lane="problem",
        kind="action",
        title="A problem is opened",
        user=str(problem.get("user") or ""),
        inputs=(
            [_item("CI", str(problem.get("ci") or ""), "servicenow")] if problem.get("ci") else []
        ),
        outputs=[_item("Problem", str(problem.get("number") or ""), "servicenow")],
        link=f"problem:{problem.get('number') or ''}",
        handoff=f"incident:{problem.get('incident') or ''}" if problem.get("incident") else "",
    )


def _proposal_event(
    row: dict[str, Any], confirmed: str, discrepancies: list[str]
) -> dict[str, Any]:
    outcome = str(row.get("outcome") or "")
    if outcome == "invalid" and confirmed:
        discrepancies.append(f"proposal: log says invalid; ServiceNow says {confirmed}")
    accepted = outcome == "ok"
    outputs = []
    if accepted:
        outputs.append(_item("Reply", "Reply accepted", "code"))
    elif outcome == "invalid":
        outputs.append(_item("Reply", "Reply was not a mechanism", "code"))
    elif outcome:
        outputs.append(_item("Reply", outcome, "code"))
    tokens = int(row.get("tokens") or 0)
    if tokens:
        outputs.append(_item("Tokens", str(tokens), "code"))
    return _step(
        when="",
        rank=4,
        lane="problem",
        kind="action" if accepted else "refusal",
        title="A mechanism is proposed",
        user="",
        inputs=[],
        outputs=outputs,
        link="proposal",
    )


def _cause_event(note: dict[str, Any]) -> dict[str, Any]:
    text = str(note.get("value") or "")
    mechanism = ""
    signals: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        found = _CONFIRMED.match(stripped)
        if found:
            mechanism = found.group(1)
        signal = _SIGNAL.match(stripped)
        if signal:
            signals[signal.group(1)] = signal.group(2)
    confirmed = bool(mechanism)
    outputs = []
    if mechanism:
        outputs.append(_item("Mechanism", mechanism, "ai"))
    return _step(
        when=str(note.get("when") or ""),
        rank=5,
        lane="problem",
        kind="decision" if confirmed else "refusal",
        title="The root cause is decided",
        user=str(note.get("user") or ""),
        inputs=[],
        outputs=outputs,
        rule={
            "name": "The four signals",
            "tag": "code",
            "checks": _signal_checks(signals),
            "outcome": "confirmed" if confirmed else "hold",
        },
        link=f"cause:{note.get('record') or ''}",
        handoff=f"problem:{note.get('record') or ''}",
    )


def _signal_checks(signals: dict[str, str]) -> list[dict[str, str]]:
    named = {
        key: value
        for key, value in signals.items()
        if value not in {"none", "True", "False", ""}
    }
    distinct = set(named.values())
    checks = []
    for key, label in _SIGNALS:
        value = signals.get(key, "none")
        if value in {"none", "False", ""}:
            result = "not evaluated"
        elif value == "True":
            result = "pass"
        elif len(distinct) > 1:
            result = "fail"
        elif len(named) >= 2 and value in distinct:
            result = "pass"
        else:
            result = "not evaluated"
        checks.append(
            {"name": label, "result": result, "tag": "code", "detail": value}
        )
    return checks


def _article_event(article: dict[str, Any]) -> dict[str, Any]:
    return _step(
        when=str(article.get("when") or ""),
        rank=6,
        lane="problem",
        kind="action",
        title="A known error is published",
        user=str(article.get("user") or ""),
        inputs=[],
        outputs=[_item("Article", str(article.get("number") or ""), "servicenow")],
        link=f"article:{article.get('number') or ''}",
        handoff=f"problem:{article.get('problem') or ''}" if article.get("problem") else "",
    )


def _change_event(change: dict[str, Any]) -> dict[str, Any]:
    outputs = [_item("Change", str(change.get("number") or ""), "servicenow")]
    if change.get("change_type"):
        outputs.append(_item("Type", str(change["change_type"]), "servicenow"))
    if change.get("state"):
        outputs.append(_item("State", str(change["state"]), "servicenow"))
    return _step(
        when=str(change.get("when") or ""),
        rank=7,
        lane="change",
        kind="action",
        title="A change is opened",
        user=str(change.get("user") or ""),
        inputs=[],
        outputs=outputs,
        link=f"change:{change.get('number') or ''}",
        handoff=f"problem:{change.get('problem') or ''}" if change.get("problem") else "",
    )


def _approval_events(
    bundle: dict[str, Any],
    hold_notes: list[dict[str, Any]],
    discrepancies: list[str],
) -> tuple[list[dict[str, Any]], set[int]]:
    logs = [
        row
        for row in bundle.get("change_audit") or []
        if str(row.get("outcome") or "") in {"approved", "rejected", "hold"}
    ]
    built = []
    consumed: set[int] = set()
    for row in bundle.get("approvals") or []:
        checks, outcome = _criteria(str(row.get("comments") or ""))
        state = str(row.get("state") or "")
        if not checks and outcome not in {"approve", "reject", "hold"} and state not in {
            "approved",
            "rejected",
        }:
            continue
        kind, title, shown = _approval_outcome(outcome, state)
        outputs = []
        hold = _hold_for(
            hold_notes,
            str(row.get("problem") or ""),
            bundle,
            str(row.get("change") or ""),
        )
        if hold:
            outputs.append(_item("Hold", str(hold.get("value") or ""), "servicenow"))
            consumed.add(id(hold))
        log_outcome = _log_outcome(logs, str(row.get("change") or ""))
        if log_outcome and log_outcome != shown:
            discrepancies.append(
                f"approval: log says {log_outcome}; ServiceNow says {shown}"
            )
        rule = None
        if checks:
            rule = {
                "name": "The eight approval criteria",
                "tag": "code",
                "checks": checks,
                "outcome": outcome or shown,
            }
        built.append(
            _step(
                when=str(row.get("when") or ""),
                rank=8,
                lane="approver",
                kind=kind,
                title=title,
                user=str(row.get("user") or ""),
                inputs=[],
                outputs=outputs,
                rule=rule,
                link=f"approval:{row.get('change') or ''}",
                handoff=f"change:{row.get('change') or ''}",
            )
        )
    return built, consumed


def _approval_outcome(outcome: str, state: str) -> tuple[str, str, str]:
    shown = outcome or state
    if outcome == "hold" or (not outcome and state == "requested"):
        return "refusal", "The approver holds the change", "hold"
    if outcome in {"approve", "approved"} or state == "approved":
        return "decision", "The approver approves the change", "approved"
    if outcome in {"reject", "rejected"} or state == "rejected":
        return "refusal", "The approver rejects the change", "rejected"
    return "refusal", "The approver holds the change", shown or "hold"


def _criteria(comments: str) -> tuple[list[dict[str, str]], str]:
    checks = []
    outcome = ""
    found: dict[str, str] = {}
    for raw in comments.splitlines():
        line = raw.strip()
        if line.startswith("outcome:"):
            outcome = line.split(":", 1)[1].strip()
            continue
        if ":" not in line:
            continue
        name, result = line.split(":", 1)
        label = _CRITERION_LABEL.get(name.strip())
        if label:
            found[name.strip()] = result.strip()
    for name, label in _CRITERIA:
        if name not in found:
            continue
        checks.append(
            {"name": label, "result": found[name], "tag": "servicenow", "detail": found[name]}
        )
    return checks, outcome


def _hold_for(
    notes: list[dict[str, Any]], problem: str, bundle: dict[str, Any], change: str
) -> dict[str, Any] | None:
    records = {problem} if problem else set()
    if not records:
        records = {
            str(row.get("problem") or "")
            for row in bundle.get("changes") or []
            if str(row.get("number") or "") == change
        }
    for note in notes:
        if str(note.get("record") or "") in records:
            return note
    return None


def _log_outcome(logs: list[dict[str, Any]], change: str) -> str:
    for row in logs:
        record = str(row.get("record") or "")
        if change and change not in record and record not in change:
            continue
        return str(row.get("outcome") or "")
    if len(logs) == 1:
        return str(logs[0].get("outcome") or "")
    return ""


def _hold_event(note: dict[str, Any]) -> dict[str, Any]:
    return _step(
        when=str(note.get("when") or ""),
        rank=9,
        lane="problem",
        kind="refusal",
        title="The case is held",
        user=str(note.get("user") or ""),
        inputs=[],
        outputs=[_item("Hold", str(note.get("value") or ""), "servicenow")],
        link=f"hold:{note.get('record') or ''}",
        handoff=f"problem:{note.get('record') or ''}",
    )


def _audit_action(row: dict[str, Any]) -> dict[str, Any]:
    action = str(row.get("action") or "step")
    outcome = str(row.get("outcome") or "")
    refused = outcome in {"refused", "invalid", "rejected"}
    outputs = []
    if outcome:
        outputs.append(_item("Outcome", outcome, "code"))
    tokens = int(row.get("tokens") or 0)
    if tokens:
        outputs.append(_item("Tokens", str(tokens), "code"))
    return _step(
        when="",
        rank=7,
        lane="change",
        kind="refusal" if refused else "action",
        title=_plain(action),
        user="",
        inputs=[],
        outputs=outputs,
        link=f"audit:{row.get('thread_id') or ''}:{action}",
    )


def _step(
    *,
    when: str,
    rank: int,
    lane: str,
    kind: str,
    title: str,
    user: str,
    inputs: list[dict[str, Any]],
    outputs: list[dict[str, Any]],
    link: str,
    handoff: str = "",
    rule: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "when": when,
        "rank": rank,
        "lane": lane,
        "kind": kind,
        "title": title,
        "user": user,
        "inputs": [item for item in inputs if item.get("value")],
        "outputs": [item for item in outputs if item.get("value")],
        "rule": rule,
        "link": link,
        "handoff": handoff,
    }


def _item(label: str, value: str, tag: str, *, keep: bool = False) -> dict[str, Any]:
    return {"label": label, "value": value, "tag": tag, "keep": keep}


def _finish(partials: list[dict[str, Any]]) -> list[dict[str, Any]]:
    timed = sorted(
        (item for item in partials if item.get("when")),
        key=lambda item: (str(item["when"]), int(item["rank"]), int(item["seq"])),
    )
    untimed = sorted(
        (item for item in partials if not item.get("when")),
        key=lambda item: (int(item["rank"]), int(item["seq"])),
    )
    ordered = list(timed)
    for item in untimed:
        index = 0
        for cursor, existing in enumerate(ordered):
            if int(existing["rank"]) <= int(item["rank"]):
                index = cursor + 1
        ordered.insert(index, item)
    links = {}
    events = []
    for item in ordered:
        if item.get("link"):
            links[str(item["link"])] = f"e{len(events) + 1}"
        events.append(item)
    rendered = []
    for index, item in enumerate(events, start=1):
        event: dict[str, Any] = {
            "id": f"e{index}",
            "lane": item["lane"],
            "kind": item["kind"],
            "title": item["title"],
        }
        user = _user(str(item.get("user") or ""))
        if user:
            event["user"] = user
        if item.get("when"):
            event["when"] = _clean(str(item["when"]), keep=False)
        source = links.get(str(item.get("handoff") or ""))
        if source:
            event["handoff_from"] = source
        inputs = _clean_items(item.get("inputs") or [])
        outputs = _clean_items(item.get("outputs") or [])
        if inputs:
            event["inputs"] = inputs
        if outputs:
            event["outputs"] = outputs
        rule = _clean_rule(item.get("rule"))
        if rule:
            event["rule"] = rule
        rendered.append(event)
    return rendered


def _clean_items(items: list[dict[str, Any]]) -> list[dict[str, str]]:
    cleaned = []
    for item in items:
        value = _clean(str(item.get("value") or ""), keep=bool(item.get("keep")))
        label = _clean(str(item.get("label") or ""), keep=False)
        if not value or not label:
            continue
        cleaned.append({"label": label, "value": value, "tag": str(item.get("tag") or "code")})
    return cleaned


def _clean_rule(rule: dict[str, Any] | None) -> dict[str, Any] | None:
    if not rule:
        return None
    checks = []
    for check in rule.get("checks") or []:
        checks.append(
            {
                "name": _clean(str(check.get("name") or ""), keep=False),
                "result": _clean(str(check.get("result") or ""), keep=False),
                "tag": str(check.get("tag") or "code"),
                "detail": _clean(str(check.get("detail") or ""), keep=False),
            }
        )
    return {
        "name": _clean(str(rule.get("name") or ""), keep=False),
        "tag": str(rule.get("tag") or "code"),
        "checks": checks,
        "outcome": _clean(str(rule.get("outcome") or ""), keep=False),
    }


def _clean(value: str, *, keep: bool) -> str:
    if keep:
        return value
    text = _URL.sub("", value)
    text = _SYS_ID.sub("", text)
    return " ".join(text.split())


def _user(value: str) -> str:
    if _SYS_ID.fullmatch(value.strip()):
        return ""
    return _clean(value, keep=False)


def _plain(action: str) -> str:
    words = action.replace("_", " ").strip()
    if not words:
        return "A step is recorded"
    return words[0].upper() + words[1:]


def _is_signal(text: str) -> bool:
    return any(_SIGNAL.match(line.strip()) for line in text.splitlines())


def _hold_code(text: str) -> str:
    first = text.strip().splitlines()[0] if text.strip() else ""
    if not first.startswith("Hold "):
        return ""
    return first[5:].split(".", 1)[0].strip()


def _confirmed_mechanism(notes: list[dict[str, Any]]) -> str:
    for note in notes:
        for line in str(note.get("value") or "").splitlines():
            found = _CONFIRMED.match(line.strip())
            if found:
                return found.group(1)
    return ""


def _folder(folder: str) -> Path:
    path = Path(folder)
    if not path.is_absolute():
        path = repo_root() / path
    return path


def _bundle(settings: Settings, scenario: str) -> dict[str, Any]:
    """Read this scenario's rows. Previous scenarios have already been deleted."""
    keep_seed = scenario == "E01" or scenario.startswith("E01-")
    seeded_key = problem_key("syn-store-cdn", "log_rotation_stopped")
    seeded_correlations = {str(row["correlation_id"]) for row in seeded_incidents()}
    with (
        open_client(settings, settings.sn_incident_user, settings.sn_incident_password) as incident,
        open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as problem,
        open_client(
            settings, settings.sn_authority_user, settings.sn_authority_password
        ) as authority,
        open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as change,
    ):
        change_rows = [
            row
            for row in rows(
                change,
                "change_request",
                CHANGES,
                [
                    "sys_id",
                    "number",
                    "correlation_id",
                    "state",
                    "type",
                    "sys_created_on",
                    "sys_created_by",
                    "cmdb_ci",
                ],
                limit=40,
            )
            if THREAD_ID.fullmatch(str(row.get("correlation_id") or ""))
        ]
        problem_rows = rows(
            problem,
            "problem",
            PROBLEMS,
            [
                "sys_id",
                "number",
                "correlation_id",
                "sys_created_on",
                "sys_created_by",
                "cmdb_ci",
                "rfc",
            ],
            limit=50,
        )
        kept_problems = [
            row
            for row in problem_rows
            if keep_seed or str(row.get("correlation_id") or "") != seeded_key
        ]
        article_rows = _articles(problem, problem_rows, kept_problems, keep_seed)
        incident_rows = _case_incidents(incident, seeded_correlations)
        names = _ci_names(incident, incident_rows, kept_problems, change_rows)
        users = _users(change, incident_rows, kept_problems, change_rows, article_rows)
        notes = _notes(authority, change, kept_problems, change_rows, users)
        approvals = _approvals(change, change_rows, kept_problems, users)
        return _assemble(
            scenario,
            incident_rows,
            kept_problems,
            article_rows,
            change_rows,
            notes,
            approvals,
            names,
            users,
        )


def _case_incidents(client: Any, seeded: set[str]) -> list[dict[str, Any]]:
    fields = [
        "sys_id",
        "number",
        "correlation_id",
        "short_description",
        "description",
        "opened_at",
        "sys_created_by",
        "cmdb_ci",
        "parent",
    ]
    arrivals = rows(client, "incident", INCIDENTS, fields, limit=200)
    deployments = rows(client, "incident", CHANGES, fields, limit=40)
    seen: set[str] = set()
    kept = []
    for row in arrivals + deployments:
        number = str(row.get("number") or "")
        correlation = str(row.get("correlation_id") or "")
        if not number or number in seen:
            continue
        deployment = bool(THREAD_ID.fullmatch(correlation))
        if not deployment and correlation in seeded:
            continue
        seen.add(number)
        row["kind"] = "deployment" if deployment else "arrival"
        kept.append(row)
    return kept


def _articles(
    client: Any,
    problem_rows: list[dict[str, Any]],
    kept: list[dict[str, Any]],
    keep_seed: bool,
) -> list[dict[str, Any]]:
    seeded_ids = {str(row.get("sys_id") or "") for row in problem_rows} - {
        str(row.get("sys_id") or "") for row in kept
    }
    found = []
    for row in rows(
        client,
        "kb_knowledge",
        ARTICLES,
        ["number", "source", "sys_created_on", "sys_created_by", "workflow_state"],
        limit=50,
    ):
        source = _ref(row.get("source"))
        if not keep_seed and source in seeded_ids:
            continue
        if str(row.get("workflow_state") or "") != "published":
            continue
        found.append(row)
    return found


def _notes(
    authority: Any,
    change: Any,
    problems: list[dict[str, Any]],
    changes: list[dict[str, Any]],
    users: dict[str, str],
) -> list[dict[str, Any]]:
    found = []
    for row in problems:
        found.extend(
            _journal(
                authority,
                "problem",
                str(row.get("sys_id") or ""),
                str(row.get("number") or ""),
                users,
            )
        )
    for row in changes:
        found.extend(
            _journal(
                change,
                "change_request",
                str(row.get("sys_id") or ""),
                str(row.get("number") or ""),
                users,
            )
        )
    return found


def _journal(
    client: Any, table: str, record_id: str, number: str, users: dict[str, str]
) -> list[dict[str, Any]]:
    if len(record_id) != 32:
        return []
    found = []
    for row in rows(
        client,
        "sys_journal_field",
        f"name={table}^element=work_notes^element_id={record_id}",
        ["value", "sys_created_on", "sys_created_by"],
        limit=80,
    ):
        author = str(row.get("sys_created_by") or "")
        found.append(
            {
                "table": table,
                "record": number,
                "value": str(row.get("value") or ""),
                "when": str(row.get("sys_created_on") or "")[:19],
                "user": users.get(author, author if "." in author else ""),
            }
        )
    return found


def _approvals(
    client: Any,
    changes: list[dict[str, Any]],
    problems: list[dict[str, Any]],
    users: dict[str, str],
) -> list[dict[str, Any]]:
    ids = [
        str(row.get("sys_id") or "")
        for row in changes
        if len(str(row.get("sys_id") or "")) == 32
    ]
    if not ids:
        return []
    numbers = {str(row.get("sys_id") or ""): str(row.get("number") or "") for row in changes}
    problem_for = {_ref(row.get("rfc")): str(row.get("number") or "") for row in problems}
    found = []
    for row in rows(
        client,
        "sysapproval_approver",
        "sysapprovalIN" + ",".join(ids),
        ["sysapproval", "state", "comments", "approver", "sys_updated_on", "sys_updated_by"],
        limit=80,
    ):
        approver = _ref(row.get("approver"))
        name = users.get(approver) or str(row.get("sys_updated_by") or "")
        if "." not in name:
            name = ""
        change_id = _ref(row.get("sysapproval"))
        found.append(
            {
                "change": numbers.get(change_id, ""),
                "problem": problem_for.get(change_id, ""),
                "state": str(row.get("state") or ""),
                "comments": str(row.get("comments") or ""),
                "when": str(row.get("sys_updated_on") or "")[:19],
                "user": name,
            }
        )
    return found


def _assemble(
    scenario: str,
    incidents: list[dict[str, Any]],
    problems: list[dict[str, Any]],
    articles: list[dict[str, Any]],
    changes: list[dict[str, Any]],
    notes: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    names: dict[str, str],
    users: dict[str, str],
) -> dict[str, Any]:
    problem_numbers = {
        str(row.get("sys_id") or ""): str(row.get("number") or "") for row in problems
    }
    history_numbers = []
    history_when = ""
    history_user = ""
    for note in notes:
        for line in str(note.get("value") or "").splitlines():
            if not line.startswith("E2E-HISTORY "):
                continue
            parts = line.split()
            if len(parts) >= 2:
                history_numbers.append(parts[1])
                history_when = str(note.get("when") or history_when)
                history_user = str(note.get("user") or history_user)
    case_ids = set()
    for row in problems:
        try:
            case_ids.add(case_id_for(str(row.get("correlation_id") or "")))
        except ValueError:
            continue
    threads = {str(row.get("correlation_id") or "") for row in changes}
    return {
        "scenario": scenario,
        "incidents": [
            {
                "kind": str(row.get("kind") or "arrival"),
                "number": str(row.get("number") or ""),
                "correlation_id": str(row.get("correlation_id") or ""),
                "short_description": str(row.get("short_description") or ""),
                "description": str(row.get("description") or ""),
                "opened_at": str(row.get("opened_at") or "")[:19],
                "user": _display_user(str(row.get("sys_created_by") or ""), users),
                "ci": names.get(_ref(row.get("cmdb_ci")), ""),
            }
            for row in incidents
        ],
        "history": {"numbers": history_numbers, "when": history_when, "user": history_user},
        "problems": [
            {
                "number": str(row.get("number") or ""),
                "when": str(row.get("sys_created_on") or "")[:19],
                "user": _display_user(str(row.get("sys_created_by") or ""), users),
                "ci": names.get(_ref(row.get("cmdb_ci")), ""),
                "incident": _parent_incident(row, incidents),
            }
            for row in problems
        ],
        "notes": [note for note in notes if note.get("record")],
        "articles": [
            {
                "number": str(row.get("number") or ""),
                "when": str(row.get("sys_created_on") or "")[:19],
                "user": _display_user(str(row.get("sys_created_by") or ""), users),
                "problem": problem_numbers.get(_ref(row.get("source")), ""),
            }
            for row in articles
        ],
        "changes": [
            {
                "number": str(row.get("number") or ""),
                "when": str(row.get("sys_created_on") or "")[:19],
                "user": _display_user(str(row.get("sys_created_by") or ""), users),
                "state": str(row.get("state") or ""),
                "change_type": str(row.get("type") or ""),
                "problem": problem_numbers.get(_ref_from_problems(row, problems), ""),
            }
            for row in changes
        ],
        "approvals": approvals,
        "incident_audit": _incident_audit(incidents),
        "change_audit": _change_audit(case_ids, threads),
    }


def _parent_incident(problem: dict[str, Any], incidents: list[dict[str, Any]]) -> str:
    problem_id = str(problem.get("sys_id") or "")
    for row in incidents:
        if _ref(row.get("parent")) == problem_id:
            return str(row.get("number") or "")
    return ""


def _ref_from_problems(change: dict[str, Any], problems: list[dict[str, Any]]) -> str:
    change_id = str(change.get("sys_id") or "")
    for row in problems:
        if _ref(row.get("rfc")) == change_id:
            return str(row.get("sys_id") or "")
    return ""


def _incident_audit(incidents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    path = repo_root() / "var" / "phase2" / "audit.jsonl"
    by_number = {str(row.get("number") or ""): str(row.get("number") or "") for row in incidents}
    by_correlation = {
        str(row.get("correlation_id") or ""): str(row.get("number") or "") for row in incidents
    }
    by_id = {str(row.get("sys_id") or ""): str(row.get("number") or "") for row in incidents}
    found = []
    for row in _jsonl(path):
        ticket = str(row.get("ticket") or "")
        number = by_number.get(ticket) or by_correlation.get(ticket) or by_id.get(ticket, "")
        if not number or _SYS_ID.fullmatch(number):
            continue
        found.append(
            {
                "ticket": number,
                "tool": str(row.get("tool") or ""),
                "outcome": str(row.get("outcome") or ""),
                "reasoning": str(row.get("reasoning") or ""),
            }
        )
    return found


def _change_audit(case_ids: set[str], threads: set[str]) -> list[dict[str, Any]]:
    path = repo_root().parent / "ChangeManagementAgent" / "var" / "audit.jsonl"
    found = []
    for row in _jsonl(path):
        thread = str(row.get("thread_id") or "")
        if thread not in case_ids and thread not in threads:
            continue
        found.append(
            {
                "thread_id": thread,
                "agent": str(row.get("agent") or ""),
                "action": str(row.get("action") or ""),
                "outcome": str(row.get("outcome") or ""),
                "tokens": int(row.get("tokens") or 0),
                "record": str(row.get("record") or ""),
            }
        )
    return found


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            found.append(row)
    return found


def _ci_names(client: Any, *groups: list[dict[str, Any]]) -> dict[str, str]:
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


def _users(client: Any, *groups: list[dict[str, Any]]) -> dict[str, str]:
    ids: set[str] = set()
    for group in groups:
        for row in group:
            for key in ("sys_created_by", "approver"):
                value = str(row.get(key) or "")
                if len(value) == 32 and _SYS_ID.fullmatch(value):
                    ids.add(value)
    if not ids:
        return {}
    found = rows(
        client,
        "sys_user",
        "sys_idIN" + ",".join(sorted(ids)),
        ["sys_id", "user_name"],
        limit=len(ids),
    )
    return {
        str(row.get("sys_id") or ""): str(row.get("user_name") or "")
        for row in found
        if row.get("sys_id")
    }


def _display_user(value: str, users: dict[str, str]) -> str:
    if value in users:
        return users[value]
    if "." in value and not _SYS_ID.fullmatch(value):
        return value
    return ""


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")
