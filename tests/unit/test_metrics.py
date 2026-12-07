"""Metric formulas on hand-made rows, and the scenario script's own arithmetic."""

import copy
from pathlib import Path

from e2e.data.scenario_script import FULL_RUN
from e2e.data.script_metrics import run_expected, seed_expected
from e2e.reports.metric_capture import load_capture, set_metrics_path, store_case
from e2e.reports.metrics import failures, format_value, measure_records, outcomes_from

_AUTHORITY = "syn.svc.change_authority"


def test_two_simulated_incidents_restore_in_a_mean_of_three_hours() -> None:
    measured = measure_records(
        {
            "incidents": [
                _incident("2026-10-01 02:00:00", "simulated", "simulated"),
                _incident("2026-10-01 04:00:00", "simulated", "simulated", state="7"),
            ]
        }
    )
    restore = measured["time_to_restore"]
    assert restore["status"] == "number"
    assert restore["clock"] == "simulated"
    assert restore["value"] == 3.0
    empty = measure_records({"incidents": []})
    assert empty["time_to_restore"]["status"] == "empty"
    assert empty["time_to_restore"]["value"] is None
    assert empty["detection_precision"] is None
    assert empty["auto_approval_rate"] is None
    assert empty["recurrence_rate"] is None
    assert empty["held_cases_by_reason"] == {}


def test_a_mixed_clock_restore_is_not_measurable() -> None:
    measured = measure_records(
        {"incidents": [_incident("2026-10-01 02:00:00", "simulated", "platform")]}
    )
    restore = measured["time_to_restore"]
    assert restore["status"] == "not_measurable"
    assert restore["value"] is None
    assert restore["clock"] == "mixed"
    text = format_value(restore)
    assert "status=not_measurable" in text
    assert "simulated" in text
    assert "platform" in text
    assert "2" not in text


def test_one_true_positive_and_one_decoy() -> None:
    measured = measure_records(
        {
            "labels": [
                {
                    "scenario": "T",
                    "ci": "syn-a",
                    "mechanism": "disk_full",
                    "planted": True,
                    "should_open": True,
                }
            ],
            "problems": [
                {
                    "scenario": "T",
                    "ci": "syn-a",
                    "state": "2",
                    "notes": [
                        "Decision confirmed. Mechanism disk_full.\nSignal a: disk_full."
                    ],
                    "note_rows": [],
                },
                {
                    "scenario": "T",
                    "ci": "syn-b",
                    "state": "2",
                    "notes": ["Hold rca_unconfirmed.\nSignal a: none."],
                    "note_rows": [("Hold rca_unconfirmed.", "2026-10-01 00:00:00")],
                },
            ],
        }
    )
    assert measured["detection_precision"] == 0.5
    assert measured["detection_recall"] == 1.0
    assert measured["root_cause_accuracy"] == 1.0
    assert measured["held_cases_by_reason"] == {"rca_unconfirmed": 1}


def test_a_later_change_on_a_held_problem_is_held() -> None:
    problems = [
        {
            "number": "PRB1",
            "state": "2",
            "change": "CHG0002",
            "correlation": "E2E-PRB-abcdef12aaaaaaaa",
            "note_rows": [("Hold autonomy_cap.", "2026-10-02 00:00:00")],
        }
    ]
    changes = [
        _change("CHG0001", "a" * 32, "SYN-E2E-E2E-abcdef12-CHG-1"),
        _change("CHG0002", "b" * 32, "SYN-E2E-E2E-abcdef12-CHG-2"),
        _change("CHG0003", "c" * 32, "SYN-E2E-E2E-ffffffff-CHG-1"),
    ]
    approvals = [
        {
            "sysapproval": "a" * 32,
            "state": "approved",
            "approver": "u" * 32,
            "sys_updated_by": "",
        }
    ]
    decided = outcomes_from(changes, problems, approvals, {"u" * 32: _AUTHORITY})
    outcomes = {row["number"]: row["outcome"] for row in decided}
    assert outcomes["CHG0001"] == "approved"
    assert outcomes["CHG0002"] == "held"
    assert "CHG0003" not in outcomes


def test_a_mixed_recurrence_candidate_is_not_measurable() -> None:
    change = {
        "number": "CHG0001",
        "state": "3",
        "close_code": "successful",
        "end_date": "2026-10-01 00:00:00",
        "end_clock": "simulated",
        "ci": "syn-a",
    }
    mixed = measure_records(
        {
            "changes": [change],
            "incidents": [
                {
                    "ci": "syn-a",
                    "opened_at": "2026-10-02 00:00:00",
                    "opened_clock": "platform",
                    "caused_by": "",
                }
            ],
        }
    )
    assert mixed["recurrence_rate"]["status"] == "not_measurable"
    assert mixed["recurrence_rate"]["value"] is None
    assert "2" not in format_value(mixed["recurrence_rate"])
    caused = measure_records(
        {
            "changes": [change],
            "incidents": [
                {
                    "ci": "syn-a",
                    "opened_at": "2026-10-02 00:00:00",
                    "opened_clock": "platform",
                    "caused_by": "CHG0001",
                }
            ],
        }
    )
    assert caused["recurrence_rate"] == 0.0


def test_script_expectations_for_a_full_run() -> None:
    metrics = run_expected(list(FULL_RUN))
    assert metrics["detection_precision"] == 0.8125
    assert metrics["detection_recall"] == 1.0
    assert metrics["root_cause_accuracy"] == 1.0
    assert metrics["auto_approval_rate"] == 0.6
    assert metrics["auto_approved_failed_rate"] == 0.5
    assert metrics["recurrence_rate"] == 0.0
    assert metrics["held_cases_by_reason"] == {
        "autonomy_cap": 2,
        "breaker_open": 1,
        "criterion_unreadable": 1,
        "emergency_not_delegated": 1,
        "fix_failed_no_alternative": 1,
        "kill_switch": 1,
        "rca_unconfirmed": 2,
    }
    assert metrics["time_to_restore"]["status"] == "not_measurable"
    assert metrics["time_to_restore"]["value"] is None
    assert metrics["time_first_incident_to_problem"]["status"] == "not_measurable"
    assert metrics["time_to_permanent_fix"]["status"] == "not_measurable"
    assert metrics["time_to_known_error"]["status"] == "platform"
    assert metrics["time_to_known_error"]["value"] is None
    assert metrics["time_problem_to_change"]["status"] == "platform"
    one = run_expected(["E02"])
    assert one["detection_precision"] == 1.0
    assert one["detection_recall"] == 1.0
    assert one["root_cause_accuracy"] == 1.0
    assert one["auto_approval_rate"] == 1.0
    assert one["auto_approved_failed_rate"] == 0.0
    assert one["recurrence_rate"] == 0.0
    assert one["held_cases_by_reason"] == {}
    none = run_expected(["E01"])
    assert none["detection_precision"] is None
    assert none["auto_approval_rate"] is None
    assert none["recurrence_rate"] is None
    seed = seed_expected()
    assert seed["time_to_restore"]["status"] == "number"
    assert seed["time_to_restore"]["clock"] == "simulated"
    assert seed["time_to_restore"]["value"] == 1.0
    assert seed["detection_recall"] is None


def test_a_count_mismatch_fails_and_a_platform_duration_does_not() -> None:
    seeded = seed_expected()
    wrong_hour = copy.deepcopy(seeded)
    wrong_hour["time_to_restore"] = {
        "status": "number",
        "clock": "simulated",
        "value": 2.0,
        "reason": "",
    }
    assert failures(wrong_hour, seeded) == ["time_to_restore"]
    expected = run_expected(["E02"])
    measured = copy.deepcopy(expected)
    measured["detection_precision"] = 0.5
    measured["time_to_known_error"] = {
        "status": "number",
        "clock": "platform",
        "value": 4.0,
        "reason": "",
    }
    measured["time_to_restore"] = {
        "status": "number",
        "clock": "simulated",
        "value": 9.0,
        "reason": "",
    }
    measured["recurrence_rate"] = {
        "status": "not_measurable",
        "clock": "mixed",
        "value": None,
        "reason": "opened_at is the platform clock and end_date is the simulated clock",
    }
    assert failures(measured, expected) == ["detection_precision"]
    missing = copy.deepcopy(expected)
    missing["recurrence_rate"] = None
    assert "recurrence_rate" in failures(missing, expected)


def test_a_capture_file_round_trip_skips_a_torn_line(tmp_path: Path, capsys) -> None:
    set_metrics_path(str(tmp_path))
    printed = capsys.readouterr().out
    assert "metrics file=" in printed
    assert "Users" not in printed
    store_case(
        "E02",
        {
            "incidents": [{"number": "INC1", "correlation": "E2E-INC-keep"}],
            "problems": [{"number": "PRB1", "note_rows": [("Hold kill_switch.", "t")]}],
            "changes": [{"number": "CHG1", "id": "secret-sys-id"}],
            "decisions": [{"number": "CHG1", "outcome": "approved", "closed": False}],
        },
    )
    capsys.readouterr()
    path = tmp_path / "run.jsonl"
    text = path.read_text(encoding="utf-8")
    assert "secret-sys-id" not in text
    path.write_text(text + "{torn", encoding="utf-8")
    records, names = load_capture(str(path))
    assert capsys.readouterr().out.strip() == "metrics file skipped 1 incomplete line"
    assert names == ["E02"]
    assert records["incidents"][0]["number"] == "INC1"
    assert records["changes"][0]["number"] == "CHG1"
    assert "id" not in records["changes"][0]
    set_metrics_path(str(tmp_path))
    assert path.read_text(encoding="utf-8") == ""
    set_metrics_path(None)


def test_the_two_metric_modules_do_not_share_a_formula() -> None:
    root = Path(__file__).resolve().parents[2]
    measured = (root / "e2e" / "reports" / "metrics.py").read_text(encoding="utf-8")
    expected = (root / "e2e" / "data" / "script_metrics.py").read_text(encoding="utf-8")
    assert "fixture_metrics" not in measured
    assert "measure_records" not in expected
    assert "records_mechanism" not in measured
    assert "from e2e.reports" not in expected
    assert "round_metric" in measured
    assert "round_metric" in expected
    assert "sn_admin_user" not in measured
    assert "sn_admin_password" not in measured
    assert not (root / "e2e" / "data" / "fixture_metrics.py").exists()


def _incident(
    resolved_at: str,
    opened_clock: str,
    resolved_clock: str,
    *,
    state: str = "6",
) -> dict[str, str]:
    return {
        "state": state,
        "opened_at": "2026-10-01 00:00:00",
        "resolved_at": resolved_at,
        "opened_clock": opened_clock,
        "resolved_clock": resolved_clock,
    }


def _change(number: str, sys_id: str, correlation: str) -> dict[str, str]:
    return {
        "number": number,
        "id": sys_id,
        "correlation": correlation,
        "state": "-5",
        "closed_at": "",
        "close_code": "",
    }
