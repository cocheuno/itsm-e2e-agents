"""The authorities decide. These tests do not call ServiceNow."""

from __future__ import annotations

from pathlib import Path

from e2e.authority.change import (
    _authored,
    _caps,
    _clock,
    _linked,
    _outcome,
    _priority,
    _risk_impact,
    _switch,
    _window,
    checklist_result,
    forced_unreadable,
    plans_result,
    problem_result,
)
from e2e.authority.reasons import CRITERION_UNREADABLE, hold_line
from e2e.authority.root_cause import accepted_confirmation, confirmed, decision_note
from e2e.data.catalog import entries
from e2e.data.world import LOGS, PHRASES

_PROBLEM_USER = "syn.svc.problem_agent"
_CHANGE_USER = "syn.svc.change_agents"
_INCIDENT_USER = "syn.svc.incident_agent"


def _plans(row: dict[str, object]) -> dict[str, str]:
    return {
        "implementation_plan": str(row["implementation_plan"]),
        "backout_plan": str(row["backout_plan"]),
        "test_plan": str(row["test_plan"]),
    }


def test_a_one_character_plan_difference_fails() -> None:
    row = dict(entries()[0])
    stored = _plans(row)
    stored["test_plan"] += "x"
    assert (
        plans_result(stored, mechanism=str(row["mechanism"]), ci_class=str(row["ci_class"]))
        == "fail"
    )
    assert (
        plans_result(_plans(row), mechanism=str(row["mechanism"]), ci_class=str(row["ci_class"]))
        == "pass"
    )


def test_a_plan_for_another_mechanism_or_class_is_rejected() -> None:
    checkout = next(row for row in entries() if row["ci"] == "syn-store-checkout")
    other = next(row for row in entries() if row["mechanism"] == "checkout_saturation")
    linux = next(
        row
        for row in entries()
        if row["mechanism"] == "log_rotation_stopped" and row["ci_class"] == "cmdb_ci_linux_server"
    )
    assert (
        plans_result(
            _plans(other),
            mechanism="log_rotation_stopped",
            ci_class=str(checkout["ci_class"]),
        )
        == "fail"
    )
    assert (
        plans_result(
            _plans(linux),
            mechanism="log_rotation_stopped",
            ci_class=str(checkout["ci_class"]),
        )
        == "fail"
    )
    assert (
        plans_result(_plans(checkout), mechanism="", ci_class="cmdb_ci_appl") == "unreadable"
    )
    assert (
        plans_result(_plans(checkout), mechanism="log_rotation_stopped", ci_class="")
        == "unreadable"
    )


def test_a_problem_without_a_confirmed_cause_is_not_approved() -> None:
    assert problem_result(None, [], problem_user=_PROBLEM_USER) == "fail"
    held = hold_line("rca_unconfirmed", "")
    assert (
        problem_result(
            {"number": "PRB1"}, [(_PROBLEM_USER, held)], problem_user=_PROBLEM_USER
        )
        == "fail"
    )
    note = "Decision confirmed. Mechanism log_rotation_stopped."
    assert (
        problem_result({"number": "PRB1"}, [(_PROBLEM_USER, note)], problem_user=_PROBLEM_USER)
        == "pass"
    )


def test_a_confirmation_counts_only_from_the_problem_user() -> None:
    note = "Decision confirmed. Mechanism log_rotation_stopped."
    agreed = {"a": "log_rotation_stopped", "b": "log_rotation_stopped", "c": "", "d": False}
    full = decision_note("log_rotation_stopped", agreed)
    problem = {"number": "PRB1"}
    assert (
        problem_result(problem, [(_INCIDENT_USER, note)], problem_user=_PROBLEM_USER) == "fail"
    )
    assert (
        problem_result(problem, [(_INCIDENT_USER, full)], problem_user=_PROBLEM_USER) == "fail"
    )
    assert (
        problem_result(problem, [(_PROBLEM_USER, full)], problem_user=_PROBLEM_USER) == "pass"
    )
    prose = LOGS[0]
    assert accepted_confirmation(prose) == ""
    assert (
        problem_result(problem, [(_PROBLEM_USER, prose)], problem_user=_PROBLEM_USER) == "fail"
    )
    mixed = note + "\n" + prose
    assert problem_result(problem, [(_PROBLEM_USER, mixed)], problem_user=_PROBLEM_USER) == "fail"
    history = "E2E-HISTORY INC0010001 E2E-INC-abc"
    assert (
        problem_result(
            problem,
            [(_PROBLEM_USER, history), (_PROBLEM_USER, full)],
            problem_user=_PROBLEM_USER,
        )
        == "pass"
    )


def test_risk_and_clock_notes_count_only_from_the_change_user() -> None:
    factors = (
        "service_criticality 0 (tier); impacted_services 0 (1); "
        "similar_change_failure_rate_12m 0 (none); change_caused_incidents_90d 0 (none); "
        "deployment_method 0 (automated); outside_maintenance_window 0 (inside); "
        "friday_evening_start 0 (no); plan_quality_failed_check 0 (0 checklist items failed); "
        "emergency 0 (normal)"
    )
    scored = f"[agent:risk] scored: low. {factors}"
    clock = "simulated now 2026-10-29 16:00:00 UTC"
    foreign = [(_INCIDENT_USER, scored), (_INCIDENT_USER, clock)]
    assert checklist_result(_authored(foreign, _CHANGE_USER) or []) == "unreadable"
    assert _clock(_authored(foreign, _CHANGE_USER) or []) == ""
    own = [(_CHANGE_USER, scored), (_CHANGE_USER, clock)]
    assert checklist_result(_authored(own, _CHANGE_USER) or []) == "pass"
    assert _clock(_authored(own, _CHANGE_USER) or []) == "2026-10-29 16:00:00"


def test_each_criterion_holds_when_its_evidence_is_missing() -> None:
    results = [
        ("linked_problem", _linked({"number": "PRB1"}, None, _PROBLEM_USER)),
        ("catalog_plans", plans_result({}, mechanism="", ci_class="cmdb_ci_appl")),
        ("risk_impact", _risk_impact({})),
        ("plan_quality", checklist_result([])),
        ("conflict_freeze_lead", _window(None, {}, None, None, "")),  # type: ignore[arg-type]
        ("open_priority", _priority(None)),
        ("autonomy_limits", _caps(None, "4")),
        ("kill_switch_breaker", _switch(None)),
    ]
    assert [result for _name, result in results] == ["unreadable"] * 8
    decision = _outcome(results)
    assert decision.outcome == "hold"
    assert decision.reason == CRITERION_UNREADABLE
    injected = _window(
        None, {}, ["simulated now 2026-10-29 16:00:00"], None, "conflicts"
    )  # type: ignore[arg-type]
    assert injected == "unreadable"
    assert not forced_unreadable("approve")
    assert not forced_unreadable("pass")
    assert not forced_unreadable("")
    assert forced_unreadable("conflicts")


def test_root_cause_needs_two_signal_types_and_no_disagreement() -> None:
    agreed = {"a": "log_rotation_stopped", "b": "log_rotation_stopped", "c": "", "d": False}
    assert confirmed("log_rotation_stopped", agreed)
    only_text = {"a": "log_rotation_stopped", "b": "", "c": "", "d": False}
    assert not confirmed("log_rotation_stopped", only_text)
    disagree = {
        "a": "log_rotation_stopped",
        "b": "worker_not_restarted",
        "c": "",
        "d": False,
    }
    assert not confirmed("log_rotation_stopped", disagree)
    assert not confirmed("not_a_mechanism", agreed)
    schedule_and_rate = {
        "a": "",
        "b": "worker_not_restarted",
        "c": "",
        "d": True,
    }
    assert confirmed("worker_not_restarted", schedule_and_rate)
    assert "Hold rca_unconfirmed." in decision_note("log_rotation_stopped", only_text)
    assert "Decision confirmed." in decision_note("log_rotation_stopped", agreed)


def test_plan_quality_is_unreadable_without_the_recorded_factor() -> None:
    factors = (
        "service_criticality 0 (tier); impacted_services 0 (1); "
        "similar_change_failure_rate_12m 0 (none); change_caused_incidents_90d 0 (none); "
        "deployment_method 0 (automated); outside_maintenance_window 0 (inside); "
        "friday_evening_start 0 (no); plan_quality_failed_check 0 (0 checklist items failed); "
        "emergency 0 (normal)"
    )
    assert checklist_result([f"[agent:risk] scored: low. {factors}"]) == "pass"
    assert checklist_result(["[agent:risk] scored: low score 1"]) == "unreadable"
    assert "log_rotation_stopped" in PHRASES


def test_runtime_modules_do_not_import_test_helpers() -> None:
    root = Path(__file__).resolve().parents[2] / "e2e"
    offenders = []
    for path in root.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "tests.helpers" in text or "accept_planted_cause" in text:
            offenders.append(path.name)
    assert offenders == []
