"""The authorities decide. These tests do not call ServiceNow."""

from __future__ import annotations

from pathlib import Path

from e2e.authority.change import checklist_result, plans_result, problem_result
from e2e.authority.reasons import hold_line
from e2e.authority.root_cause import confirmed, decision_note
from e2e.data.catalog import entries
from e2e.data.world import PHRASES


def test_a_one_character_plan_difference_fails() -> None:
    row = dict(entries()[0])
    stored = {
        "implementation_plan": str(row["implementation_plan"]),
        "backout_plan": str(row["backout_plan"]),
        "test_plan": str(row["test_plan"]) + "x",
    }
    assert plans_result(stored, [row]) == "fail"
    exact = {
        "implementation_plan": str(row["implementation_plan"]),
        "backout_plan": str(row["backout_plan"]),
        "test_plan": str(row["test_plan"]),
    }
    assert plans_result(exact, [row]) == "pass"


def test_a_problem_without_a_confirmed_cause_is_not_approved() -> None:
    assert problem_result(None, "") == "fail"
    assert problem_result({"number": "PRB1"}, hold_line("rca_unconfirmed", "")) == "fail"
    note = "Decision confirmed. Mechanism log_rotation_stopped."
    assert problem_result({"number": "PRB1"}, note) == "pass"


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
