"""Checks for decision evidence read back from ServiceNow.

The authority comment is the journal value on the approval row. The decision
note and the hold line are problem work notes. A go is a change work note.
These functions do not call ServiceNow.
"""

from __future__ import annotations

import re

from e2e.authority.go_no_go import RULE_NAME
from e2e.authority.reasons import HOLDS
from e2e.authority.root_cause import accepted_confirmation

CRITERIA = (
    "linked_problem",
    "catalog_plans",
    "risk_impact",
    "plan_quality",
    "conflict_freeze_lead",
    "open_priority",
    "autonomy_limits",
    "kill_switch_breaker",
)

_RESULT = re.compile(r"^(pass|fail|unreadable)$")
_SIGNAL = re.compile(r"^Signal ([abcd]): \S.*\.$")
_FIRED = re.compile(r"^Fired: .+\.$")
_GO = re.compile(r"^\[agent:authorization\] go_no_go: (go|no-go) by (\S+): \S.*$")


def comment_gap(text: str, *, outcome: str) -> str:
    """Empty when ``text`` is the authority comment for this outcome.

    Eight criterion lines, each with a result, and one outcome line. Any other
    line, including the platform's approval-history preamble, is a gap.
    """
    if outcome not in {"approve", "reject", "hold"}:
        return "outcome line"
    found: dict[str, str] = {}
    seen = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("outcome:"):
            if seen:
                return "outcome line"
            seen = line[len("outcome:") :].strip()
            if seen != outcome:
                return "outcome line"
            continue
        name, sep, result = line.partition(":")
        if not sep:
            return "extra line"
        name = name.strip()
        result = result.strip()
        if name not in CRITERIA or not _RESULT.fullmatch(result) or name in found:
            return "extra line"
        found[name] = result
    if any(name not in found for name in CRITERIA):
        return "criterion"
    if not seen:
        return "outcome line"
    return ""


def confirmation_gap(text: str) -> str:
    """Empty when this journal entry is a confirmation plus four signal lines."""
    if not accepted_confirmation(text):
        return "confirmation"
    if _letters(text) != {"a", "b", "c", "d"}:
        return "signal lines"
    return ""


def hold_decision_gap(text: str, code: str) -> str:
    """Empty when the decision itself is the hold line plus four signal lines."""
    if code not in HOLDS:
        return "hold line"
    lines = [raw.strip() for raw in text.splitlines() if raw.strip()]
    if not lines or lines[0] != f"Hold {code}.":
        return "hold line"
    for line in lines[1:]:
        if _SIGNAL.fullmatch(line) or _FIRED.fullmatch(line):
            continue
        return "hold line"
    if _letters(text) != {"a", "b", "c", "d"}:
        return "signal lines"
    return ""


def hold_line_gap(text: str, code: str) -> str:
    """Empty when a note records this hold reason code."""
    if code not in HOLDS:
        return "hold line"
    prefix = f"Hold {code}."
    for raw in text.splitlines():
        line = raw.strip()
        if line == prefix or line.startswith(prefix + " "):
            return ""
    return "hold line"


def go_line(text: str) -> str:
    """The go line whose decider is the rule, or empty."""
    for raw in text.splitlines():
        match = _GO.fullmatch(raw.strip())
        if match and match.group(1) == "go" and match.group(2) == RULE_NAME:
            return raw.strip()
    return ""


def _letters(text: str) -> set[str]:
    found: set[str] = set()
    for raw in text.splitlines():
        match = _SIGNAL.fullmatch(raw.strip())
        if match:
            found.add(match.group(1))
    return found
