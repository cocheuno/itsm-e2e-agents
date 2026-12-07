"""Seed checks, cleanup, and ServiceNow read-back shared by the scenarios.

Nothing here decides a cause, an approval, or a go.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from cm_agents.clock import pin
from cm_agents.servicenow.client import ServiceNowError

from e2e.case_graph import clear_hooks
from e2e.counts import format_counts, snapshot
from e2e.errors import WorldError
from e2e.guard import assert_run_quiet, deployment_incident_ids
from e2e.instance import http_failure, open_client
from e2e.readback import (
    comment_gap,
    confirmation_gap,
    go_line,
    hold_decision_gap,
    hold_line_gap,
)
from e2e.settings import Settings
from e2e.simulator.registry import clear as clear_delivered


def reset_simulator() -> None:
    """Drop deployment-simulator state at a scenario boundary.

    A later scenario must not inherit a PROD failure. Callers do not reset
    between two changes of one scenario.
    """
    from cm_agents.deploy.simulator import reset_state

    from e2e.adapters.change import bind_change_repo

    bind_change_repo()
    reset_state()


def graph_mark() -> dict[str, int]:
    """Cumulative change-graph usage. A scenario subtracts this from a later read."""
    from e2e.adapters.change import graph_usage

    return graph_usage()


def print_usage(label: str, before: dict[str, int]) -> dict[str, int]:
    """Print this step's proposal usage and the graph delta since ``before``."""
    from e2e.adapters.change import graph_usage
    from e2e.case_graph import last_result

    current = graph_usage()
    llm = last_result().get("llm") or {}
    print(
        f"{label} llm prompt={int(llm.get('prompt_tokens') or 0)} "
        f"completion={int(llm.get('completion_tokens') or 0)} "
        f"llm_latency_ms={int(llm.get('latency_ms') or 0)} "
        f"graph calls={current['calls']} tokens={current['tokens']} "
        f"latency_ms={current['latency_ms']} "
        f"delta_calls={current['calls'] - before['calls']} "
        f"delta_tokens={current['tokens'] - before['tokens']} "
        f"delta_latency_ms={current['latency_ms'] - before['latency_ms']}"
    )
    return current


def emit_held_report() -> None:
    """Run ``e2e report held`` in a child process so the log names that command.

    The child reads ServiceNow. It does not decide a case. A failure stops
    the scenario before cleanup.
    """
    import subprocess
    import sys

    print("e2e report held")
    completed = subprocess.run(
        [sys.executable, "-m", "e2e.cli", "report", "held"],
        check=False,
    )
    if completed.returncode != 0:
        raise WorldError(f"e2e report held exited {completed.returncode}")


def configure_case(
    settings: Settings,
    threads: list[str],
    overlay: Any,
    base_uri: str,
    *,
    focus: frozenset[str] | None = None,
) -> None:
    """Install the overlay. This does not clear the open case result."""
    from e2e.case_graph import Hooks, configure

    configure(
        Hooks(
            overlay=overlay,
            base_uri=base_uri,
            threads=threads,
            focus=focus,
        )
    )


def incident_row(settings: Settings, correlation: str, fields: list[str]) -> dict[str, Any]:
    """The one incident for this correlation, read as the incident user."""
    with open_client(
        settings, settings.sn_incident_user, settings.sn_incident_password
    ) as reader:
        try:
            rows = reader.get_table(
                "incident",
                query=f"correlation_id={correlation}",
                fields=fields,
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("incident read", exc) from None
    if len(rows) != 1:
        raise WorldError(f"incidents={len(rows)}")
    return rows[0]


def problem_notes(settings: Settings, problem_id: str) -> list[str]:
    """Problem work notes, read as the authority user."""
    notes = _journal(
        settings,
        settings.sn_authority_user,
        settings.sn_authority_password,
        table="problem",
        element="work_notes",
        record_id=problem_id,
        action="problem notes",
    )
    return [text for _who, text in notes]


def change_record(settings: Settings, thread_id: str, fields: list[str]) -> dict[str, Any]:
    """The one change for this thread, read as the change user."""
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        try:
            rows = agent.get_table(
                "change_request",
                query=f"correlation_id={thread_id}",
                fields=fields,
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("change read", exc) from None
    if len(rows) != 1:
        raise WorldError(f"changes={len(rows)}")
    return rows[0]


def approval_states(settings: Settings, change_id: str) -> list[str]:
    """Approval-row states for one change, read as the change user."""
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        try:
            rows = agent.get_table(
                "sysapproval_approver",
                query=f"sysapproval={change_id}",
                fields=["state"],
                limit=40,
            )
        except ServiceNowError as exc:
            raise http_failure("approval rows", exc) from None
    return [str(row.get("state") or "") for row in rows]


def thursday_window(moment: str, service: str) -> tuple[str, str]:
    """The next Thursday maintenance span that meets lead time and skips a freeze.

    Tuesday spans are Wednesday in GMT, which is the blackout. Those are skipped.
    """
    from datetime import timedelta

    from cm_agents.data.import_time import EASTERN, UTC, parse_utc
    from cm_agents.enablement.windows import earliest_window

    from e2e.authority.policy import load_policy

    now = parse_utc(moment)
    occupied: list[tuple[Any, Any]] = []
    freezes = list(load_policy()["freezes"])
    for _ in range(8):
        span = earliest_window(
            now=now,
            duration=timedelta(hours=2),
            tier=2,
            service=service,
            lead_business_days=2,
            freezes=freezes,
            occupied=occupied,
        )
        if span is None:
            raise WorldError("no maintenance window")
        start, end = span
        if start.astimezone(EASTERN).weekday() == 3:
            pattern = "%Y-%m-%d %H:%M:%S"
            return (
                start.astimezone(UTC).strftime(pattern),
                end.astimezone(UTC).strftime(pattern),
            )
        occupied.append((start, end))
    raise WorldError("no Thursday window")


def service_of(settings: Settings, ci_name: str) -> str:
    """The service named on this CI. The change user reads it. Admin is not used."""
    from e2e.evidence import decision_world

    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        world = decision_world(agent)
    return str(world.ci_index.get(ci_name, {}).get("service") or "")


def finish_owned(
    require_before: Callable[[], None],
    take_snapshot: Callable[[], Any],
    work: Callable[[], None],
    cleanup: Callable[[Any], None],
    require_after: Callable[[], None],
) -> None:
    """Start from the seeded snapshot. Delete what work created on both paths.

    ``require_before`` runs first. A failure there means leftovers, so work
    and cleanup are not called. Once a snapshot exists, cleanup runs on pass
    and on failure. When both fail, the work error is the one that propagates.
    """
    caught: BaseException | None = None
    keep: Any = None
    try:
        require_before()
        keep = take_snapshot()
        work()
    except BaseException as exc:
        caught = exc
    try:
        if keep is not None:
            cleanup(keep)
            require_after()
    except BaseException as exc:
        if caught is None:
            caught = exc
        elif isinstance(exc, WorldError):
            print(f"scenario cleanup failed {exc}")
        else:
            print(f"scenario cleanup failed {type(exc).__name__}")
    if caught is not None:
        raise caught


def publish_case(settings: Settings, label: str) -> None:
    """Export the case and capture its rows. Capture still runs when export fails."""
    from e2e.reports.case_export import export_if_requested
    from e2e.reports.metric_capture import capture_if_requested, note_capture_failure

    export_error: BaseException | None = None
    try:
        export_if_requested(settings, label)
    except BaseException as exc:
        export_error = exc
    try:
        capture_if_requested(settings, label)
    except BaseException as exc:
        setattr(exc, "publish_kind", "capture")
        if export_error is None:
            raise
        note_capture_failure(exc)
    if export_error is not None:
        setattr(export_error, "publish_kind", "export")
        raise export_error


def note_publish_failure(exc: BaseException) -> None:
    """Print the export or capture failure and keep the scenario error."""
    from e2e.reports.case_export import note_export_failure
    from e2e.reports.metric_capture import note_capture_failure

    if getattr(exc, "publish_kind", "") == "capture":
        note_capture_failure(exc)
        return
    note_export_failure(exc)


def run_cleaned(
    settings: Settings,
    threads: list[str],
    label: str,
    body: Callable[[list[str]], None],
) -> None:
    """Start from the seeded counts, run body, then audit and delete what body created.

    Cleanup reads sys_audit before the delete. E02 uses that same cleanup.
    A Phase 5 scenario uses this function so it gets the same assertion.
    The delete is ``delete_owned``.
    """
    from e2e.scenario_e02 import _cleanup, _snapshot

    clear_hooks()
    clear_delivered()
    reset_simulator()
    correlations: list[str] = []

    def work(created: list[str]) -> None:
        caught: BaseException | None = None
        try:
            body(created)
        except BaseException as exc:
            caught = exc
        try:
            publish_case(settings, label)
        except BaseException as exc:
            if caught is None:
                raise
            note_publish_failure(exc)
        if caught is not None:
            raise caught

    try:
        finish_owned(
            lambda: require_seeded(settings, label, "before"),
            lambda: _snapshot(settings),
            lambda: work(correlations),
            lambda keep: _cleanup(settings, threads, keep, correlations),
            lambda: require_seeded(settings, label, "after"),
        )
    finally:
        pin(None)
        clear_hooks()
        clear_delivered()
        reset_simulator()


def require_seeded(settings: Settings, label: str, when: str) -> None:
    from e2e.scenario_e02 import SEEDED

    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        counts = snapshot(admin)
    for key, value in SEEDED.items():
        if counts[key] != value:
            raise WorldError(f"seeded state required {when} {format_counts(counts)}")
    print(f"{label} {when} {format_counts(counts)}")


def cluster_correlations(cluster: str) -> frozenset[str]:
    from e2e.data.fixtures import build_incidents

    found = {
        str(row["correlation_id"])
        for row in build_incidents()
        if row["cluster"] == cluster
    }
    if not found:
        raise WorldError(f"cluster {cluster} has no correlations")
    return frozenset(found)


def guard(
    settings: Settings,
    threads: list[str],
    correlations: list[str],
    stamp: str,
    label: str,
) -> None:
    allowed: set[str] = set()
    if correlations:
        allowed.update(_arrival_ids(settings, correlations))
    with open_client(settings, settings.sn_incident_user, settings.sn_incident_password) as reader:
        allowed.update(deployment_incident_ids(reader, set(threads)))
        outside = assert_run_quiet(reader, stamp, allowed)
    print(f"{label} guard={outside}")


def print_decision(
    settings: Settings,
    threads: list[str],
    problem_key: str,
    label: str,
    *,
    confirmed: bool = True,
    hold_code: str = "",
    deployed: bool = False,
    rows_stay_requested: bool = False,
) -> None:
    """Fail unless ServiceNow has this scenario's decision evidence.

    Problem notes are read as the authority user. Approval comments and the go
    note are read as the change user. Neither read uses the admin user. The
    comments column and a problem-user journal query are not the evidence.
    """
    if problem_key:
        _assert_problem(settings, problem_key, label, confirmed=confirmed, hold_code=hold_code)
    _assert_changes(
        settings,
        threads,
        label,
        deployed=deployed,
        rows_stay_requested=rows_stay_requested,
    )


def problem_row(settings: Settings, key: str) -> dict[str, Any]:
    with open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as reader:
        try:
            rows = reader.get_table(
                "problem",
                query=f"correlation_id={key}",
                fields=["sys_id", "number", "state", "known_error"],
                limit=2,
            )
        except ServiceNowError as exc:
            raise http_failure("problem", exc) from None
    if len(rows) != 1:
        raise WorldError(f"problems for the case={len(rows)}")
    return rows[0]


def count_problems_on(settings: Settings, ci_name: str) -> int:
    from e2e.counts import PROBLEMS

    with open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as reader:
        try:
            cis = reader.get_table("cmdb_ci", query=f"name={ci_name}", fields=["sys_id"], limit=2)
        except ServiceNowError as exc:
            raise http_failure("ci", exc) from None
        if len(cis) != 1:
            raise WorldError(f"ci rows={len(cis)}")
        ci_id = str(cis[0].get("sys_id") or "")
        try:
            rows = reader.get_records(
                "problem",
                query=f"{PROBLEMS}^cmdb_ci={ci_id}",
                fields=["sys_id"],
                page_size=20,
                max_records=20,
            )
        except ServiceNowError as exc:
            raise http_failure("problems on ci", exc) from None
    return len(rows)


def _assert_problem(
    settings: Settings,
    key: str,
    label: str,
    *,
    confirmed: bool,
    hold_code: str,
) -> None:
    if not confirmed and not hold_code:
        raise WorldError(f"{label} hold code was empty")
    row = problem_row(settings, key)
    problem_id = str(row.get("sys_id") or "")
    print(
        f"{label} problem={row.get('number') or 'empty'} "
        f"state={row.get('state') or 'empty'} "
        f"known_error={row.get('known_error') or 'empty'}"
    )
    notes = _journal(
        settings,
        settings.sn_authority_user,
        settings.sn_authority_password,
        table="problem",
        element="work_notes",
        record_id=problem_id,
        action="problem notes",
    )
    author = settings.sn_problem_user
    if confirmed:
        matched = [text for who, text in notes if who == author and confirmation_gap(text) == ""]
        if not matched:
            raise WorldError(f"{label} confirmation was not readable")
        print(f"{label} note author={author}")
        print(f"{label} note:\n{matched[0]}")
    else:
        matched = [
            text
            for who, text in notes
            if who == author and hold_decision_gap(text, hold_code) == ""
        ]
        if not matched:
            raise WorldError(f"{label} decision hold was not readable")
        print(f"{label} note author={author}")
        print(f"{label} note:\n{matched[0]}")
    if confirmed and hold_code:
        holds = [
            text
            for who, text in notes
            if who == author and hold_line_gap(text, hold_code) == ""
        ]
        if not holds:
            raise WorldError(f"{label} hold {hold_code} was not on the problem")
        print(f"{label} hold author={author}")
        print(f"{label} hold:\n{holds[0]}")


def _assert_changes(
    settings: Settings,
    threads: list[str],
    label: str,
    *,
    deployed: bool,
    rows_stay_requested: bool,
) -> None:
    if not threads:
        if deployed or rows_stay_requested:
            raise WorldError(f"{label} change was not opened")
        print(f"{label} approvals=0")
        return
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        for thread_id in threads:
            _assert_one_change(
                settings,
                agent,
                thread_id,
                label,
                deployed=deployed,
                rows_stay_requested=rows_stay_requested,
            )


def _assert_one_change(
    settings: Settings,
    agent: Any,
    thread_id: str,
    label: str,
    *,
    deployed: bool,
    rows_stay_requested: bool,
) -> None:
    try:
        changes = agent.get_table(
            "change_request",
            query=f"correlation_id={thread_id}",
            fields=["sys_id", "type", "state", "close_code", "sys_created_by"],
            limit=2,
        )
    except ServiceNowError as exc:
        raise http_failure("change read", exc) from None
    if len(changes) != 1:
        if deployed or rows_stay_requested:
            raise WorldError(f"{label} changes={len(changes)}")
        print(f"{label} changes={len(changes)}")
        return
    change = changes[0]
    print(
        f"{label} type={change.get('type') or 'empty'} "
        f"state={change.get('state') or 'empty'} "
        f"close={change.get('close_code') or 'empty'} "
        f"created_by={change.get('sys_created_by') or 'empty'}"
    )
    change_id = str(change.get("sys_id") or "")
    try:
        rows = agent.get_table(
            "sysapproval_approver",
            query=f"sysapproval={change_id}",
            fields=["sys_id", "state", "approver", "sys_updated_by"],
            limit=40,
        )
    except ServiceNowError as exc:
        raise http_failure("approval rows", exc) from None
    if rows_stay_requested:
        states = [str(row.get("state") or "") for row in rows]
        decided = [state for state in states if state in {"approved", "rejected"}]
        if decided or "requested" not in states:
            raise WorldError(
                f"{label} approvals requested="
                f"{states.count('requested')} decided={len(decided)}"
            )
    if not rows:
        if deployed:
            _assert_go(agent, change_id, label)
        print(f"{label} approvals=0")
        return
    names = _user_names(agent, [_ref(row.get("approver")) for row in rows])
    for row in rows:
        name = names.get(_ref(row.get("approver"))) or str(row.get("sys_updated_by") or "")
        state = str(row.get("state") or "")
        print(f"{label} approval approver={name or 'empty'} state={state or 'empty'}")
        if state not in {"approved", "rejected"}:
            continue
        outcome = "approve" if state == "approved" else "reject"
        comment = _authority_comment(
            agent,
            str(row.get("sys_id") or ""),
            outcome,
            settings.sn_authority_user,
        )
        if not comment:
            raise WorldError(f"{label} approval comment was not readable")
        print(f"{label} approval comment:\n{comment}")
    if deployed:
        _assert_go(agent, change_id, label)


def _authority_comment(agent: Any, approval_id: str, outcome: str, authority_user: str) -> str:
    if len(approval_id) != 32:
        return ""
    try:
        rows = agent.get_table(
            "sys_journal_field",
            query=f"name=sysapproval_approver^element=comments^element_id={approval_id}",
            fields=["value", "sys_created_by"],
            limit=10,
        )
    except ServiceNowError as exc:
        raise http_failure("approval comment", exc) from None
    matched = [
        str(row.get("value") or "")
        for row in rows
        if str(row.get("sys_created_by") or "") == authority_user
        and comment_gap(str(row.get("value") or ""), outcome=outcome) == ""
    ]
    return matched[0] if matched else ""


def _assert_go(agent: Any, change_id: str, label: str) -> None:
    try:
        rows = agent.get_table(
            "sys_journal_field",
            query=f"name=change_request^element=work_notes^element_id={change_id}",
            fields=["value", "sys_created_by"],
            limit=80,
        )
    except ServiceNowError as exc:
        raise http_failure("go note", exc) from None
    found = ""
    for row in rows:
        line = go_line(str(row.get("value") or ""))
        if line:
            found = line
            break
    if not found:
        raise WorldError(f"{label} go decision was not readable")
    print(f"{label} go: {found}")


def _journal(
    settings: Settings,
    user: str,
    password: str,
    *,
    table: str,
    element: str,
    record_id: str,
    action: str,
) -> list[tuple[str, str]]:
    with open_client(settings, user, password) as reader:
        try:
            rows = reader.get_table(
                "sys_journal_field",
                query=f"name={table}^element={element}^element_id={record_id}",
                fields=["value", "sys_created_by"],
                limit=80,
            )
        except ServiceNowError as exc:
            raise http_failure(action, exc) from None
    return [
        (str(row.get("sys_created_by") or ""), str(row.get("value") or ""))
        for row in rows
    ]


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


def _arrival_ids(settings: Settings, correlations: list[str]) -> set[str]:
    with open_client(settings, settings.sn_incident_user, settings.sn_incident_password) as reader:
        try:
            rows = reader.get_records(
                "incident",
                query="correlation_idIN" + ",".join(correlations),
                fields=["sys_id"],
                page_size=20,
                max_records=20,
            )
        except ServiceNowError as exc:
            raise http_failure("arrival ids", exc) from None
    return {str(row.get("sys_id") or "") for row in rows if row.get("sys_id")}


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")
