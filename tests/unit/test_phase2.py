"""Phase 2 decisions that do not touch the instance."""

from datetime import datetime
from pathlib import Path

import pytest
from cm_agents.data.import_time import UTC

from e2e.data.arrivals import due_arrivals, e01_arrival
from e2e.data.fixtures import build_incidents, seeded_incidents
from e2e.errors import WorldError
from e2e.phase2 import arrival_rows
from e2e.scenario_common import finish_owned
from e2e.simulator.resolver import outcome_for
from e2e.tick import arrival_tick_result, combine_tick


def test_e01_arrival_stays_out_of_the_seed_and_the_backtest_population():
    arrival = e01_arrival()
    correlations = {row["correlation_id"] for row in build_incidents()}
    assert arrival["correlation_id"] not in correlations
    assert len(seeded_incidents()) == 101


def test_the_pinned_clock_delivers_five_e02_arrivals_and_e01():
    moment = datetime(2026, 10, 24, 16, 0, tzinfo=UTC)
    rows = due_arrivals(moment)
    assert sum(row["scenario"] == "E02" for row in rows) == 5
    assert sum(row["scenario"] == "E01" for row in rows) == 1
    early = due_arrivals(datetime(2026, 10, 20, 9, 0, tzinfo=UTC))
    assert early == []
    one = due_arrivals(datetime(2026, 10, 20, 16, 0, tzinfo=UTC))
    assert [row["scenario"] for row in one] == ["E02"]


def test_the_failed_gate_dictionary_has_no_rows_key():
    """Phase 2 read result["rows"] on the idle scenario tick and raised KeyError.

    That dictionary is _triage_open merged with on_tick. Neither side puts
    the handled arrivals on it. arrival_rows still reads the key.
    """
    handled = {
        "created": 0,
        "triaged": 0,
        "matched": 0,
        "restored": 0,
        "skipped": 0,
        "outside": 0,
        "harmful": 0,
    }
    case = {
        "created": 0,
        "advanced": 0,
        "signature": (0, 0, ()),
        "changed": False,
    }
    signature = (
        handled["triaged"],
        handled["matched"],
        handled["restored"],
        case["signature"],
    )
    observed = {**handled, **case, "signature": signature}
    assert "rows" not in observed
    with pytest.raises(KeyError) as caught:
        arrival_rows(observed)
    assert caught.value.args == ("rows",)


def test_arrival_tick_result_keeps_the_rows_phase2_reads():
    stamp = "2026-12-05 20:00:00"
    rows = [
        {
            "correlation_id": "E2E-INC-E01-ARR-001",
            "scenario": "E01",
            "sys_updated_on": stamp,
        }
    ]
    rows.extend(
        {
            "correlation_id": f"E2E-INC-E02-ARR-00{index}",
            "scenario": "E02",
            "sys_updated_on": stamp,
        }
        for index in range(5)
    )
    first = arrival_tick_result(
        rows,
        created=6,
        triaged=6,
        matched=1,
        restored=5,
        skipped=0,
        outside=0,
        harmful=0,
    )
    second = arrival_tick_result(
        [dict(item) for item in rows],
        created=0,
        triaged=0,
        matched=0,
        restored=0,
        skipped=6,
        outside=0,
        harmful=0,
    )
    assert first["known_error"] == 1
    assert first["restored"] == 5
    assert [item["sys_updated_on"] for item in arrival_rows(first)] == [
        item["sys_updated_on"] for item in arrival_rows(second)
    ]
    got = arrival_rows(second)
    assert sum(item["scenario"] == "E01" for item in got) == 1
    assert sum(item["scenario"] == "E02" for item in got) == 5
    assert not second["created"]
    assert not second["triaged"]
    assert not second["known_error"]
    assert not second["restored"]


def test_scenario_tick_merge_keeps_rows_when_the_handler_omits_them():
    handled = {
        "created": 0,
        "triaged": 0,
        "matched": 0,
        "restored": 0,
        "outside": 0,
    }
    case = {"created": 0, "advanced": 0, "signature": (0, 0, ()), "changed": False}
    merged = combine_tick(handled, case)
    assert merged["rows"] == []
    assert arrival_rows(merged) == []
    assert merged["signature"] == (0, 0, 0, (0, 0, ()))
    assert merged["created"] == 0


def test_owned_session_fails_fast_and_still_deletes_on_failure(capsys):
    """Leftovers stop the run before a write. A later failure still deletes."""
    calls: list[str] = []

    def refuse() -> None:
        calls.append("before")
        raise WorldError("seeded state required before incidents=107")

    with pytest.raises(WorldError, match="seeded state required before"):
        finish_owned(
            refuse,
            lambda: calls.append("snapshot"),
            lambda: calls.append("work"),
            lambda _keep: calls.append("cleanup"),
            lambda: calls.append("after"),
        )
    assert calls == ["before"]

    cleaned: list[object] = []
    finish_owned(
        lambda: None,
        lambda: {"incident": {"seeded"}},
        lambda: None,
        lambda keep: cleaned.append(keep),
        lambda: cleaned.append("after"),
    )
    assert cleaned == [{"incident": {"seeded"}}, "after"]

    cleaned.clear()

    def fail() -> None:
        raise WorldError("tick failed")

    with pytest.raises(WorldError, match="tick failed"):
        finish_owned(
            lambda: None,
            lambda: {"incident": {"seeded"}},
            fail,
            lambda keep: cleaned.append(keep),
            lambda: cleaned.append("after"),
        )
    assert cleaned == [{"incident": {"seeded"}}, "after"]

    def refuse_delete(_keep: object) -> None:
        raise WorldError("delete refused on incident")

    with pytest.raises(WorldError, match="tick failed"):
        finish_owned(
            lambda: None,
            lambda: {"incident": set()},
            fail,
            refuse_delete,
            lambda: cleaned.append("after-should-not-run"),
        )
    assert "after-should-not-run" not in cleaned
    assert "scenario cleanup failed delete refused on incident" in capsys.readouterr().out


def test_phase2_uses_the_shared_cleanup_and_stops_when_the_seed_is_wrong(monkeypatch):
    import e2e.phase2 as phase2

    events: list[object] = []

    def run_cleaned(settings, threads, label, body):
        events.append((label, list(threads)))
        body([])

    class _Report:
        ok = True

        def text(self) -> str:
            return "doctor ok"

    monkeypatch.setattr(phase2, "run_cleaned", run_cleaned)
    monkeypatch.setattr(phase2, "_execute", lambda settings: events.append("execute"))
    monkeypatch.setattr(
        phase2,
        "run_doctor",
        lambda settings: events.append("doctor") or _Report(),
    )
    monkeypatch.setattr(phase2, "pin", lambda moment: events.append(("pin", moment is None)))
    assert phase2.run_phase2(object()) == 0
    assert ("phase 2", []) in events
    assert "execute" in events
    assert "doctor" in events
    assert events.index(("pin", True)) < events.index("doctor")

    def leftovers(settings, threads, label, body):
        events.append("leftovers")
        raise WorldError("seeded state required before incidents=107")

    monkeypatch.setattr(phase2, "run_cleaned", leftovers)
    events.clear()
    with pytest.raises(WorldError, match="seeded state required before"):
        phase2.run_phase2(object())
    assert "leftovers" in events
    assert "doctor" not in events
    assert "execute" not in events
    assert ("pin", True) in events


def test_phase2_cleanup_goes_through_the_guarded_delete():
    root = Path(__file__).resolve().parents[2]
    phase2 = (root / "e2e" / "phase2.py").read_text(encoding="utf-8")
    common = (root / "e2e" / "scenario_common.py").read_text(encoding="utf-8")
    cleanup = (root / "e2e" / "scenario_e02.py").read_text(encoding="utf-8")
    records = (root / "e2e" / "scenario_records.py").read_text(encoding="utf-8")
    assert "run_cleaned(" in phase2
    assert "finish_owned(" in common
    assert "_cleanup(" in common
    assert "delete_unkept(" in cleanup
    assert "delete_owned(" in records


def test_the_resolver_resolves_and_does_not_hold():
    row = next(
        item for item in build_incidents() if item["scenario"] == "E02" and not item["history"]
    )
    outcome = outcome_for(row)
    assert outcome["state"] == "6"
    assert outcome["close_code"] == "Solution provided"
    assert "hold_reason" not in outcome
    assert outcome["close_notes"]
