"""Change graph adapter. The change repository is not edited.

The authority re-reads ServiceNow and writes the approval comment. An empty
resume dict does not resume this graph. A hold writes the reason on the
problem and does not approve the row.
"""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import time
import traceback
from collections.abc import Callable
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from cm_agents.clock import pin
from cm_agents.data.import_time import parse_utc
from cm_agents.graphs.runner import resume_change, start_change
from cm_agents.servicenow.changes import STATE_CLOSED, move_state, update_fields
from cm_agents.servicenow.client import ServiceNowError
from cm_agents.settings import load_settings as load_graph_settings

from e2e.adapters.incident import ref
from e2e.adapters.problem import note, read_problem, set_rfc
from e2e.authority.change import apply
from e2e.authority.change import evaluate as decide_change
from e2e.authority.go_no_go import evaluate as decide_go
from e2e.authority.policy import limit
from e2e.authority.reasons import RESCHEDULE_LIMIT, ROLLBACK_FAILED, hold_line, interrupt_hold
from e2e.authority.rfc import completion_patch, gaps_from_journal
from e2e.contracts import FixCatalogEntry, intake_request_from_catalog, to_intake_dict
from e2e.errors import WorldError
from e2e.instance import http_failure, open_client
from e2e.paths import repo_root
from e2e.scenario_records import require_thread_id
from e2e.settings import Settings

GRAPH_RUN = "e2e-case"
# An empty dict is an interrupt-id map in this LangGraph build, so the graph
# would stay on the current interrupt. The change CLI sends this instead.
AUTH_RESUME = {"continue": "true"}
CHANGE_FIELDS = [
    "sys_id",
    "number",
    "state",
    "type",
    "risk",
    "close_code",
    "closed_at",
    "start_date",
    "end_date",
    "correlation_id",
    "implementation_plan",
    "backout_plan",
    "test_plan",
]


def approval_query(change_id: str, user_id: str) -> str:
    """The requested approval row that belongs to this user."""
    return f"sysapproval={change_id}^state=requested^approver={user_id}"


def safe_detail(exc: Exception) -> str:
    text = str(exc)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\b[0-9a-f]{32}\b", "", text)
    text = re.sub(r"[A-Za-z]:\\[^\s'\"]+", "", text)
    text = re.sub(r"/(?:Users|home)/\S+", "", text)
    text = " ".join(text.split())
    return text[:180]


def forget_thread_memory(change_repo: Path, thread_id: str) -> None:
    """Drop one finished thread's checkpoint and deploy replay.

    The harness deletes the change, then the next run reuses the thread id.
    LangGraph keeps the old review, so a new change is reported closed while
    it is still Scheduled. Other threads in those files stay.
    """
    _forget_checkpoint(change_repo / "var" / "checkpoints.sqlite", thread_id)
    _forget_sim(change_repo / "var" / "sim_state.json", thread_id)


def bind_change_repo() -> Path:
    """Point the installed cm_agents copy at the sibling change repository.

    The e2e environment installs cm_agents as a copy. Its repo_root walks
    parents for the first pyproject.toml and lands in this repository, so the
    graph would read fixtures, policy, checkpoints, and audit from the wrong
    tree. Modules that imported the name keep their own binding, so each
    loaded module is updated. Later imports see the replaced function.
    """
    import cm_agents.settings as cm_settings

    change = repo_root().parent / "ChangeManagementAgent"
    if not (change / "pyproject.toml").is_file():
        raise WorldError("change repository was not found")
    if not (change / "data" / "synthetic" / "fixtures.json").is_file():
        raise WorldError("change fixtures were not found")

    def bound() -> Path:
        return change

    for name, module in list(sys_modules()):
        if module is None:
            continue
        if name != "cm_agents" and not name.startswith("cm_agents."):
            continue
        if callable(getattr(module, "repo_root", None)):
            module.repo_root = bound
    cm_settings.repo_root = bound
    return change


def run_change(
    settings: Settings,
    writer: Any,
    threads: list[str],
    *,
    thread_id: str,
    problem_id: str,
    problem_number: str,
    catalog: FixCatalogEntry,
    linked: int,
    ci_name: str,
    requester: str,
    proposed_start: str,
    proposed_end: str,
    requested_at: str,
    clock: str,
    fault_injection: str = "",
    before_decision: Callable[[Any, str], None] | None = None,
    fail_env: str = "",
    fail_step: str = "",
    incident_number: str = "",
    stop_before_deploy: bool = False,
) -> dict[str, Any]:
    """Run one change. Standard is pre-authorized. The authority decides a normal change."""
    threads.append(thread_id)
    os.environ["CM_AGENTS_RUN"] = GRAPH_RUN
    bind_change_repo()
    graph_settings = load_graph_settings()
    if graph_settings.sn_instance_url != settings.sn_instance_url:
        raise WorldError("change settings do not match this instance")
    request = to_intake_dict(
        intake_request_from_catalog(
            catalog,
            problem_number=problem_number,
            confirmed_mechanism=catalog.mechanism,
            linked_incident_count=linked,
            ci_name=ci_name,
            requester=requester,
            proposed_start=proposed_start,
            proposed_end=proposed_end,
            recurrence_rate=0.0,
            expected_incidents_prevented=linked,
            incident_number=incident_number or None,
        )
    )
    request["simulated_now"] = requested_at
    if fail_env and fail_step:
        request["fail_at"] = {"env": fail_env, "step": _fail_step(catalog, fail_step)}
    with open_client(
        settings, settings.sn_agent_user, settings.sn_agent_password
    ) as agent, open_client(
        settings, settings.sn_authority_user, settings.sn_authority_password
    ) as authority:
        existing = _find_change(agent, thread_id)
        status: dict[str, str] | None = None
        if existing is None:
            forget_thread_memory(bind_change_repo(), thread_id)
            print("case graph memory cleared")
            status = _graph_call(start_change, graph_settings, request, thread_id)
            _repin(clock)
            status = _clear_gaps(
                status,
                graph_settings,
                agent,
                writer,
                thread_id,
                problem_id,
                problem_number,
                ci_name,
                catalog,
                clock,
            )
            existing = _find_change(agent, thread_id)
        if existing is None:
            raise WorldError("change was not created")
        print(
            "case window "
            f"{existing.get('start_date') or 'empty'} {existing.get('end_date') or 'empty'}"
        )
        change_id = str(existing["sys_id"])
        kind = str(existing.get("type") or "").strip().lower()
        set_rfc(writer, problem_id, change_id)
        number = str(existing.get("number") or "")
        note(writer, problem_id, f"Change {number}. Thread {thread_id}.")
        if kind == "standard":
            return _finish_standard(agent, writer, problem_id, thread_id, change_id, status)
        if str(existing.get("state") or "") == "3":
            return existing
        if status is None:
            status = {
                "interrupt": "authorization",
                "step": "assess",
                "state": str(existing.get("state") or ""),
                "change": number,
            }
        return _drive(
            agent,
            authority,
            writer,
            graph_settings,
            status,
            thread_id,
            change_id,
            problem_id,
            catalog,
            clock,
            settings.sn_authority_user,
            settings.sn_problem_user,
            settings.sn_agent_user,
            fault_injection,
            before_decision,
            stop_before_deploy,
        )


def _fail_step(catalog: FixCatalogEntry, fail_step: str) -> str:
    """``first`` is the strategy's first simulator step. Any other name is used as given."""
    if fail_step != "first":
        return fail_step
    from cm_agents.deploy.simulator import steps_for

    return steps_for(str(catalog.deployment_strategy))[0]


def graph_usage() -> dict[str, int]:
    from cm_agents.audit import audit_path, summarize

    summary = summarize(run=GRAPH_RUN)
    latency = 0
    path = audit_path()
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("run") != GRAPH_RUN or not row.get("model"):
                continue
            latency += int(row.get("latency_ms") or 0)
    return {
        "calls": int(summary["calls"]),
        "tokens": int(summary["tokens"]),
        "latency_ms": latency,
    }


def sys_modules():
    import sys

    return list(sys.modules.items())


def _repin(clock: str) -> None:
    if clock:
        pin(parse_utc(clock))


def _forget_checkpoint(path: Path, thread_id: str) -> None:
    if not path.is_file():
        return
    with sqlite3.connect(path) as conn:
        conn.execute("DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,))
        conn.execute("DELETE FROM writes WHERE thread_id = ?", (thread_id,))


def _forget_sim(path: Path, thread_id: str) -> None:
    if not path.is_file():
        return
    state = json.loads(path.read_text(encoding="utf-8"))
    threads = dict(state.get("threads") or {})
    if thread_id not in threads:
        return
    threads.pop(thread_id, None)
    state["threads"] = threads
    path.write_text(json.dumps(state), encoding="utf-8")


def failure_line(exc: BaseException) -> str:
    """Type, a short message, and the last frames. Paths are cut to the last parts."""
    frames = traceback.extract_tb(exc.__traceback__)
    shown = []
    for frame in frames[-8:]:
        parts = Path(frame.filename).parts[-3:]
        shown.append(f"{'/'.join(parts)}:{frame.lineno} {frame.name}")
    tail = " frames=" + " | ".join(shown) if shown else ""
    return f"type={type(exc).__name__} {safe_detail(exc)}{tail}"


def _graph_call(fn: Any, *args: Any) -> dict[str, str]:
    buffer = io.StringIO()
    try:
        with redirect_stdout(buffer):
            code = fn(*args)
    except Exception as exc:
        print(f"change graph status=none {failure_line(exc)}")
        raise WorldError("change graph failed") from exc
    parsed = {"interrupt": "", "step": "", "state": "", "change": ""}
    for line in buffer.getvalue().splitlines():
        for key in parsed:
            prefix = f"{key}: "
            if line.startswith(prefix):
                parsed[key] = line[len(prefix) :].strip()
    print(
        "case interrupt="
        f"{parsed['interrupt']} step={parsed['step']} "
        f"state={parsed['state']} change={parsed['change']}"
    )
    if code != 0:
        raise WorldError(f"change graph stopped at step {parsed['step'] or 'unknown'}")
    return parsed


def _clear_gaps(
    status: dict[str, str],
    graph_settings: Any,
    agent: Any,
    writer: Any,
    thread_id: str,
    problem_id: str,
    problem_number: str,
    ci_name: str,
    catalog: FixCatalogEntry,
    clock: str,
) -> dict[str, str]:
    """Fill requester_info from the problem and the catalog. Anything else holds."""
    seen = 0
    while status["interrupt"] == "requester_info":
        seen += 1
        if seen > 2:
            _hold(writer, problem_id, "rfc_incomplete", "intake asked again")
        current = _find_change(agent, thread_id)
        if current is None:
            _hold(writer, problem_id, "rfc_incomplete", "change was not created")
        lines = _journal_lines(agent, str(current["sys_id"]))
        gaps = gaps_from_journal(lines or [])
        patch = None if lines is None else completion_patch(
            gaps,
            problem_number=problem_number,
            ci_name=ci_name,
            catalog=catalog,
        )
        if not patch:
            _hold(writer, problem_id, "rfc_incomplete", "; ".join(gaps) or "intake gap")
        status = _graph_call(resume_change, graph_settings, thread_id, patch)
        _repin(clock)
    return status


def _finish_standard(
    agent: Any,
    writer: Any,
    problem_id: str,
    thread_id: str,
    change_id: str,
    status: dict[str, str] | None,
) -> dict[str, Any]:
    """A standard change is pre-authorized. Its template plans are not compared."""
    if status is not None and status["interrupt"] not in {"", "none"}:
        raise WorldError(f"standard change stopped at {status['interrupt']} {status['step']}")
    final, state, close_code = _closed_change(agent, thread_id)
    print(f"case readback state={state or 'empty'} close_code={close_code or 'empty'}")
    if state != "3" or close_code != "successful":
        raise WorldError("change did not close successful")
    if ref(read_problem(writer, problem_id).get("rfc")) != change_id:
        raise WorldError("problem rfc did not read back")
    print("case plans=template rfc=set")
    return final


def _drive(
    agent: Any,
    authority: Any,
    writer: Any,
    graph_settings: Any,
    status: dict[str, str],
    thread_id: str,
    change_id: str,
    problem_id: str,
    catalog: FixCatalogEntry,
    clock: str,
    authority_user: str,
    problem_user: str,
    change_user: str,
    fault_injection: str,
    before_decision: Callable[[Any, str], None] | None,
    stop_before_deploy: bool,
) -> dict[str, Any]:
    """Approve each requested step, then apply go/no-go. One counter bounds reschedules."""
    probed = False
    approvals = 0
    tries = 0
    cap = limit("reschedule_limit")
    while status["interrupt"] in {"authorization", "go_no_go", "rollback_failed"}:
        if status["interrupt"] == "rollback_failed":
            code = interrupt_hold("rollback_failed") or ROLLBACK_FAILED
            _hold(writer, problem_id, code, status["interrupt"])
        if status["interrupt"] == "authorization":
            approvals += 1
            if approvals > 2 * (cap + 1):
                raise WorldError("change asked for more approvals than the reschedule limit")
            until = _until_state(status["step"])
            if before_decision is not None and not probed:
                before_decision(agent, change_id)
                probed = True
            _decide(
                authority,
                writer,
                change_id,
                problem_id,
                authority_user,
                problem_user,
                change_user,
                fault_injection,
            )
            _wait_state(agent, authority, change_id, until, authority_user)
            status = _graph_call(resume_change, graph_settings, thread_id, AUTH_RESUME)
            _repin(clock)
            continue
        if stop_before_deploy:
            current = _find_change(agent, thread_id)
            if current is None:
                raise WorldError("change was not created")
            print(f"case stopped before deploy state={current.get('state') or 'empty'}")
            return current
        choice = decide_go(authority, change_id, authority_user=authority_user)
        status = _graph_call(resume_change, graph_settings, thread_id, choice.resume())
        _repin(clock)
        if choice.go:
            break
        tries += 1
        if tries > cap:
            _hold(writer, problem_id, RESCHEDULE_LIMIT, choice.reason)
        if status["interrupt"] not in {"authorization", "go_no_go"}:
            code = choice.reason_code or RESCHEDULE_LIMIT
            _hold(writer, problem_id, code, choice.reason)
    if status["interrupt"] == "rollback_failed":
        code = interrupt_hold("rollback_failed") or ROLLBACK_FAILED
        _hold(writer, problem_id, code, status["interrupt"])
    if status["interrupt"] != "none":
        raise WorldError(f"change stopped at {status['interrupt']} state {status['state']}")
    final, state, close_code = _closed_change(agent, thread_id)
    print(f"case readback state={state or 'empty'} close_code={close_code or 'empty'}")
    if state == "3" and close_code == "unsuccessful":
        _assert_plans(final, catalog)
        if ref(read_problem(writer, problem_id).get("rfc")) != change_id:
            raise WorldError("problem rfc did not read back")
        print("case plans=match rfc=set unsuccessful")
        return final
    if state != "3" or close_code != "successful":
        raise WorldError("change did not close successful")
    _assert_plans(final, catalog)
    if ref(read_problem(writer, problem_id).get("rfc")) != change_id:
        raise WorldError("problem rfc did not read back")
    print("case plans=match rfc=set")
    return final


def _decide(
    authority: Any,
    writer: Any,
    change_id: str,
    problem_id: str,
    authority_user: str,
    problem_user: str,
    change_user: str,
    fault_injection: str,
) -> None:
    decision = decide_change(
        authority,
        change_id,
        authority_user=authority_user,
        problem_user=problem_user,
        change_user=change_user,
        fault_injection=fault_injection,
    )
    if decision.outcome == "hold":
        _hold(writer, problem_id, decision.reason, decision.comment, decision.detail)
    apply(authority, change_id, decision, authority_user)
    if decision.outcome == "reject":
        assert_authority_only(authority, change_id, authority_user)
        raise WorldError(f"change rejected {decision.reason}")


def _until_state(step: str) -> str:
    if step == "assess":
        return "-3"
    if step == "authorize":
        return "-2"
    raise WorldError(f"change stopped at authorization {step or 'empty'}")


def _hold(
    writer: Any, problem_id: str, code: str, evidence: str, detail: str = ""
) -> None:
    note(writer, problem_id, hold_line(code, detail))
    detail = " ".join(evidence.split())
    if detail:
        note(writer, problem_id, detail)
    raise WorldError(f"hold {code}")


def _journal_lines(agent: Any, change_id: str) -> list[str] | None:
    try:
        rows = agent.get_table(
            "sys_journal_field",
            query=f"name=change_request^element=work_notes^element_id={change_id}",
            fields=["value"],
            limit=40,
        )
    except ServiceNowError:
        return None
    return [str(row.get("value") or "") for row in rows]


def _wait_state(
    agent: Any,
    authority: Any,
    change_id: str,
    until_state: str,
    user_name: str,
) -> None:
    deadline = time.time() + 180
    while time.time() < deadline:
        state = _change_state(agent, change_id)
        print(f"case approval state={state}")
        if state == until_state:
            time.sleep(3)
            confirmed = _change_state(agent, change_id)
            print(f"case approval confirmed={confirmed}")
            if confirmed == until_state:
                assert_authority_only(authority, change_id, user_name)
                return
        time.sleep(2)
    assert_authority_only(authority, change_id, user_name)
    raise WorldError(f"change did not reach state {until_state}")


def _find_change(agent: Any, thread_id: str) -> dict[str, Any] | None:
    try:
        rows = agent.get_table(
            "change_request",
            query=f"correlation_id={thread_id}",
            fields=CHANGE_FIELDS,
            limit=2,
        )
    except ServiceNowError as exc:
        raise http_failure("change read", exc) from None
    if len(rows) > 1:
        raise WorldError("more than one change uses the thread id")
    return rows[0] if rows else None


def _assert_plans(record: dict[str, Any], catalog: FixCatalogEntry) -> None:
    for field in ("implementation_plan", "backout_plan", "test_plan"):
        stored = str(record.get(field) or "")
        expected = str(getattr(catalog, field))
        if stored != expected:
            raise WorldError(f"plan field {field} does not match the catalog")


def stamp_field(value: object) -> str:
    from e2e.adapters.incident import stamp

    return stamp(value)


def _closed_change(agent: Any, thread_id: str) -> tuple[dict[str, Any], str, str]:
    found = _await_close(agent, thread_id, 8)
    if found is not None:
        return found
    current = _find_change(agent, thread_id)
    if current is None:
        raise WorldError("change disappeared after close")
    print(
        "case close reverted state="
        f"{current.get('state') or 'empty'} close_code={current.get('close_code') or 'empty'}"
    )
    _reclose(agent, str(current.get("sys_id") or ""))
    print("case close reasserted")
    found = _await_close(agent, thread_id, 10)
    if found is not None:
        return found
    final = _find_change(agent, thread_id)
    if final is None:
        raise WorldError("change disappeared after close")
    return final, str(final.get("state") or ""), str(final.get("close_code") or "")


def _reclose(agent: Any, change_id: str) -> None:
    """Walk Scheduled, Implement, Review, then Closed.

    Close code is refused while the record is still Scheduled.
    """
    state = _change_state(agent, change_id)
    try:
        if state == "-2":
            state = str(move_state(agent, "normal", change_id, "-1").get("state") or "")
            print(f"case reclose state={state or 'empty'}")
        if state == "-1":
            state = str(move_state(agent, "normal", change_id, "0").get("state") or "")
            print(f"case reclose state={state or 'empty'}")
        if state == "0":
            update_fields(agent, change_id, {"close_code": "successful"})
            state = str(move_state(agent, "normal", change_id, STATE_CLOSED).get("state") or "")
            print(f"case reclose state={state or 'empty'}")
    except ServiceNowError as exc:
        raise http_failure("change close", exc) from None


def _await_close(
    agent: Any, thread_id: str, seconds: float
) -> tuple[dict[str, Any], str, str] | None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        final = _find_change(agent, thread_id)
        if final is None:
            raise WorldError("change disappeared after close")
        state = str(final.get("state") or "")
        close_code = str(final.get("close_code") or "")
        if state == "3" and close_code == "successful":
            time.sleep(3)
            again = _find_change(agent, thread_id)
            if again is None:
                raise WorldError("change disappeared after close")
            if str(again.get("state") or "") == "3" and str(again.get("close_code") or "") == (
                "successful"
            ):
                return again, "3", "successful"
        time.sleep(2)
    return None


def _require_our_change(agent: Any, change_id: str) -> None:
    """The authority approves only a change whose correlation is our thread id."""
    try:
        record = agent.get_record("change_request", change_id, fields=["correlation_id"])
    except ServiceNowError as exc:
        raise http_failure("change correlation", exc) from None
    require_thread_id(str(record.get("correlation_id") or ""))


def assert_authority_only(client: Any, change_id: str, authority_user: str) -> None:
    """Fail, naming the user, when someone else approved or rejected this change."""
    _require_our_change(client, change_id)
    try:
        rows = client.get_table(
            "sysapproval_approver",
            query=f"sysapproval={change_id}^stateINapproved,rejected",
            fields=["state", "approver", "sys_updated_by"],
            limit=40,
        )
    except ServiceNowError as exc:
        raise http_failure("approval rows", exc) from None
    if len(rows) >= 40:
        raise WorldError("approval rows exceeded the check")
    names = _user_names(client, [_reference(row.get("approver")) for row in rows])
    for row in rows:
        approver_id = _reference(row.get("approver"))
        name = names.get(approver_id) or str(row.get("sys_updated_by") or "")
        if name != authority_user:
            raise WorldError(f"approval decided by {name or 'unknown'}")


def _reference(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")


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


def _change_state(agent: Any, change_id: str) -> str:
    try:
        record = agent.get_record("change_request", change_id, fields=["state", "approval"])
    except ServiceNowError as exc:
        raise http_failure("change state", exc) from None
    return str(record.get("state") or "")
