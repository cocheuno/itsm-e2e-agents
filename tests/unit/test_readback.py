"""Decision evidence is accepted only in the shape ServiceNow stores."""

from __future__ import annotations

from e2e.authority.change import _comment
from e2e.authority.reasons import CRITERION_UNREADABLE, RCA_UNCONFIRMED
from e2e.authority.root_cause import decision_note
from e2e.readback import (
    CRITERIA,
    comment_gap,
    confirmation_gap,
    go_line,
    hold_decision_gap,
    hold_line_gap,
)

_SIGNAL = {
    "a": "log_rotation_stopped",
    "b": "log_rotation_stopped",
    "c": "",
    "d": False,
    "fired": [],
}


def _approved() -> str:
    return _comment("approve", [(name, "pass") for name in CRITERIA])


def test_an_approval_comment_names_every_criterion_and_the_outcome() -> None:
    text = _approved()
    assert comment_gap(text, outcome="approve") == ""
    assert comment_gap(text, outcome="reject") == "outcome line"
    pairs = [
        ("catalog_plans", "fail") if name == "catalog_plans" else (name, "pass")
        for name in CRITERIA
    ]
    rejected = _comment("reject", pairs)
    assert comment_gap(rejected, outcome="reject") == ""
    assert "catalog_plans: fail" in rejected


def test_a_comment_missing_a_criterion_or_wrapped_by_the_platform_is_not_the_comment() -> None:
    lines = _approved().splitlines()
    assert comment_gap("\n".join(lines[:-2]), outcome="approve") == "criterion"
    wrapped = "SYN-E2E authority rejected the task. Approval comments: " + _approved()
    assert comment_gap(wrapped, outcome="approve") == "extra line"
    assert comment_gap("", outcome="approve") == "criterion"


def test_a_confirmation_keeps_the_four_signal_lines() -> None:
    text = decision_note("log_rotation_stopped", _SIGNAL)
    assert confirmation_gap(text) == ""
    assert confirmation_gap(text + "\nThe checkout timed out.") == "confirmation"
    assert confirmation_gap("Decision confirmed. Mechanism log_rotation_stopped.") == "signal lines"


def test_an_unconfirmed_decision_is_the_hold_line_and_the_signal_lines() -> None:
    text = decision_note("none", {"a": "", "b": "", "c": "", "d": False, "fired": []})
    assert hold_decision_gap(text, RCA_UNCONFIRMED) == ""
    assert confirmation_gap(text) == "confirmation"
    assert hold_decision_gap(text, CRITERION_UNREADABLE) == "hold line"
    assert "Signal a: none." in text
    assert "Signal d: False." in text


def test_a_later_hold_is_its_own_note() -> None:
    assert hold_line_gap("Hold criterion_unreadable.", CRITERION_UNREADABLE) == ""
    assert hold_line_gap("Hold criterion_unreadable. conflicts", CRITERION_UNREADABLE) == ""
    assert hold_line_gap("criterion_unreadable", CRITERION_UNREADABLE) == "hold line"


def test_a_deployed_change_names_the_go_rule_as_decider() -> None:
    line = "[agent:authorization] go_no_go: go by go_no_go: inside the approved window"
    assert go_line(line) == line
    assert go_line("[agent:authorization] go_no_go: no-go by go_no_go: outside") == ""
    assert go_line("[agent:authorization] go_no_go: go by operator: inside") == ""
