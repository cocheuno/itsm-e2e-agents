"""E07 treats not_required approvers as part of an approval."""

from __future__ import annotations

from e2e.scenario_e07 import schedule_approved


def test_not_required_rows_still_count_as_approved() -> None:
    assert schedule_approved("-2:approved,approved,not_required")


def test_a_requested_or_rejected_row_is_not_approved() -> None:
    assert not schedule_approved("-2:approved,requested")
    assert not schedule_approved("-2:approved,rejected")
    assert not schedule_approved("-2:not_required")
    assert not schedule_approved("-4:approved")
    assert not schedule_approved("-2")
