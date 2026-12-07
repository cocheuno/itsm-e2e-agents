"""E12 accepts the approval shape this instance writes."""

from __future__ import annotations

from e2e.scenario_e12 import scheduled_approval


def test_not_required_rows_are_a_scheduled_approval() -> None:
    states = ["not_required", "approved", "not_required", "approved"]
    assert scheduled_approval("-2", states)


def test_a_requested_or_rejected_row_is_not_scheduled() -> None:
    assert not scheduled_approval("-2", ["approved", "requested"])
    assert not scheduled_approval("-2", ["approved", "rejected"])
    assert not scheduled_approval("-2", ["not_required", "not_required"])
    assert not scheduled_approval("-4", ["approved", "not_required"])
    assert not scheduled_approval("-2", ["approved"])
