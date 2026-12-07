"""The authorities decide. These tests do not call ServiceNow."""

from __future__ import annotations

from pathlib import Path

from e2e.authority.change import (
    _authored,
    _caps,
    _clock,
    _delegation_detail,
    _limit_hold,
    _linked,
    _outcome,
    _priority,
    _risk_impact,
    _switch,
    _window,
    cap_detail,
    checklist_result,
    criterion_detail,
    forced_unreadable,
    plans_result,
    problem_result,
)
from e2e.authority.limits import Ledger, cap_clause, rebuild, rollback_marked, within_caps
from e2e.authority.reasons import (
    AUTONOMY_CAP,
    BREAKER_OPEN,
    CRITERION_UNREADABLE,
    KILL_SWITCH,
    ROLLBACK_FAILED,
    hold_line,
    interrupt_hold,
)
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


def _ledger(**overrides: object) -> Ledger:
    values: dict[str, object] = {
        "approved_on_service": 0,
        "open_on_ci": 0,
        "breaker_open": False,
        "impacted_services": 1,
        "tier": 2,
        "kill_switch": False,
        "open_priority": 0,
        "readable": True,
    }
    values.update(overrides)
    return Ledger(**values)  # type: ignore[arg-type]


def _eight(**marks: str) -> list[tuple[str, str]]:
    names = (
        "linked_problem",
        "catalog_plans",
        "risk_impact",
        "plan_quality",
        "conflict_freeze_lead",
        "open_priority",
        "autonomy_limits",
        "kill_switch_breaker",
    )
    return [(name, marks.get(name, "pass")) for name in names]


def test_a_limit_failure_holds_and_a_content_failure_rejects() -> None:
    capped = _ledger(approved_on_service=2)
    reason, detail = _limit_hold(capped, "4")
    assert reason == AUTONOMY_CAP
    assert detail == "auto_approved_normal_per_service_per_7_days"
    assert within_caps(capped, risk="4") == "fail"
    decision = _outcome(
        _eight(autonomy_limits="fail"),
        limit_reason=reason,
        detail=detail,
    )
    assert decision.outcome == "hold"
    assert decision.reason == AUTONOMY_CAP
    assert decision.detail == detail
    assert "autonomy_limits: fail" in decision.comment
    assert decision.comment.endswith("outcome: hold")
    assert hold_line(AUTONOMY_CAP, detail) == f"Hold {AUTONOMY_CAP}. {detail}"

    opened = _ledger(open_on_ci=1)
    assert cap_clause(opened, "4") == "open_auto_approved_per_ci"
    wide = _ledger(impacted_services=2)
    assert cap_clause(wide, "4") == "blast_radius_max_services"
    tier = _ledger(tier=1)
    assert cap_clause(tier, "3") == "tier1_requires_low_risk"
    assert cap_clause(_ledger(approved_on_service=2, open_on_ci=1), "4").startswith(
        "auto_approved"
    )

    killed = _ledger(kill_switch=True, breaker_open=True, approved_on_service=2)
    assert _switch(killed) == "fail"
    assert _limit_hold(killed, "4") == (KILL_SWITCH, "")
    kill = _outcome(_eight(kill_switch_breaker="fail"), limit_reason=KILL_SWITCH)
    assert kill.outcome == "hold"
    assert kill.reason == KILL_SWITCH
    assert kill.detail == ""
    assert kill.comment.endswith("outcome: hold")

    broken = _ledger(breaker_open=True)
    assert _limit_hold(broken, "4") == (BREAKER_OPEN, "")
    breaker = _outcome(
        _eight(kill_switch_breaker="fail"),
        limit_reason=BREAKER_OPEN,
    )
    assert breaker.reason == BREAKER_OPEN
    assert breaker.outcome == "hold"

    content = _outcome(_eight(catalog_plans="fail"))
    assert content.outcome == "reject"
    assert content.reason == "catalog_plans"
    assert content.comment.endswith("outcome: reject")

    both = _outcome(
        _eight(catalog_plans="fail", autonomy_limits="fail"),
        limit_reason=AUTONOMY_CAP,
        detail="open_auto_approved_per_ci",
    )
    assert both.outcome == "hold"
    assert both.reason == AUTONOMY_CAP
    assert "catalog_plans: fail" in both.comment

    unread = _outcome(
        _eight(autonomy_limits="unreadable"),
        limit_reason=KILL_SWITCH,
    )
    assert unread.outcome == "hold"
    assert unread.reason == CRITERION_UNREADABLE


def test_a_failed_rollback_note_opens_the_breaker() -> None:
    from cm_agents.data.import_time import parse_utc

    from e2e.evidence import DecisionWorld

    assert interrupt_hold("rollback_failed") == ROLLBACK_FAILED
    assert interrupt_hold("authorization") == ""
    note = "[agent:deployment] rollback_failed: rollback did not verify"
    assert rollback_marked(note)
    assert not rollback_marked("[agent:deployment] rolled_back: verified")

    change_id = "a" * 32
    user_id = "b" * 32
    ci_id = "c" * 32
    thread = "SYN-E2E-E2E-abcdef12-CHG-1"
    moment = parse_utc("2026-10-23 00:00:00")

    class _Client:
        def __init__(self, journal: str) -> None:
            self.journal = journal

        def get_records(self, table: str, **_kwargs: object) -> list[dict[str, str]]:
            if table == "change_request":
                return [
                    {
                        "sys_id": change_id,
                        "correlation_id": thread,
                        "cmdb_ci": ci_id,
                        "state": "-1",
                        "type": "normal",
                        "close_code": "",
                        "closed_at": "",
                        "start_date": "2026-10-23 00:00:00",
                    }
                ]
            if table == "incident":
                return []
            raise AssertionError(table)

        def get_table(self, table: str, **_kwargs: object) -> list[dict[str, str]]:
            if table == "sysapproval_approver":
                return [
                    {
                        "sysapproval": change_id,
                        "approver": user_id,
                        "sys_updated_by": "syn.svc.change_authority",
                    }
                ]
            if table == "sys_user":
                return [{"sys_id": user_id, "user_name": "syn.svc.change_authority"}]
            if table == "sys_journal_field":
                return [{"value": self.journal}]
            raise AssertionError(table)

    world = DecisionWorld(
        ci_index={
            "syn-ful-inventory": {
                "service": "SYN Order Fulfillment",
                "schedule": "SYN Tier-2/3 Maintenance (Tue/Thu 20:00-23:00)",
                "ci_class": "cmdb_ci_appl",
            }
        },
        id_to_name={ci_id: "syn-ful-inventory"},
    )

    def ledger(journal: str, subject: str) -> Ledger:
        return rebuild(
            _Client(journal),
            world,
            ci_name="syn-ful-inventory",
            service="SYN Order Fulfillment",
            now=moment,
            authority_user="syn.svc.change_authority",
            subject_id=subject,
        )

    opened = ledger(note, "d" * 32)
    assert opened.breaker_open
    assert opened.readable
    assert opened.breaker_evidence == (
        "SYN-E2E-E2E-abcdef12-CHG-1 recorded a failed rollback. "
        "The window ends 2026-11-06 00:00:00.",
    )
    assert not ledger("[agent:deployment] rolled_back: verified", "d" * 32).breaker_open
    assert not ledger(note, change_id).breaker_open


def test_hold_notes_name_the_facts_behind_the_code() -> None:
    counted = _ledger(approved_on_service=2, seven_day_changes=("CHG1", "CHG2"))
    reason, detail = _limit_hold(counted, "4")
    assert reason == AUTONOMY_CAP
    line = hold_line(AUTONOMY_CAP, detail)
    assert "Hold autonomy_cap. auto_approved_normal_per_service_per_7_days" in line
    assert "Changes counted: CHG1, CHG2." in line
    opened = _ledger(open_on_ci=1, open_ci_changes=("CHG3",))
    assert cap_detail("open_auto_approved_per_ci", opened) == (
        "open_auto_approved_per_ci. Changes counted: CHG3."
    )
    assert cap_detail("blast_radius_max_services", opened) == "blast_radius_max_services"
    assert criterion_detail(["plan_quality"]) == "Criterion plan_quality."
    assert criterion_detail(["plan_quality", "conflict_freeze_lead"]) == (
        "Criteria plan_quality, conflict_freeze_lead."
    )
    unread = _outcome(_eight(plan_quality="unreadable"))
    assert unread.detail == "Criterion plan_quality."
    assert hold_line(CRITERION_UNREADABLE, unread.detail).startswith(
        "Hold criterion_unreadable. Criterion plan_quality."
    )
    evidence = "CHG9 closed unsuccessful. The window ends 2026-12-21 01:30:58."
    broken = _ledger(breaker_open=True, breaker_evidence=(evidence,))
    reason, detail = _limit_hold(broken, "4")
    decision = _outcome(
        _eight(kill_switch_breaker="fail"),
        limit_reason=reason,
        detail=detail,
    )
    assert decision.reason == BREAKER_OPEN
    assert decision.detail == evidence
    assert "CHG9" in hold_line(BREAKER_OPEN, decision.detail)
    assert "window ends" in hold_line(BREAKER_OPEN, decision.detail)
    assert _delegation_detail("standard", "4") == "Criterion change type."
    assert _delegation_detail("normal", "9") == "Criterion risk."
    assert _delegation_detail("emergency", "1") == ""
    assert _delegation_detail("normal", "4") == ""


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
