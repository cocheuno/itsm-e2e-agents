"""Root-cause authority. The model proposes a mechanism. This module decides."""

from __future__ import annotations

import re
from typing import Any

from e2e.authority.reasons import RCA_UNCONFIRMED, hold_line
from e2e.data.world import CI_SPECIFIC, PHRASES

_DECISION = re.compile(r"^Decision confirmed\. Mechanism ([a-z0-9_]+)\.$")
_SIGNAL = re.compile(r"^Signal [abcd]: \S.*\.$")
_FIRED = re.compile(r"^Fired: .+\.$")


def confirmed(proposed: str, signal: dict[str, Any]) -> bool:
    """True only for a closed-list mechanism with two supporting signal types.

    One of those types is not the text signal. A firing signal that names a
    different mechanism keeps the cause unconfirmed.
    """
    if proposed not in PHRASES:
        return False
    named = {
        key: str(signal.get(key) or "")
        for key in ("a", "b", "c")
        if str(signal.get(key) or "")
    }
    if any(value != proposed for value in named.values()):
        return False
    support = {key for key, value in named.items() if value == proposed}
    if bool(signal.get("d")) and proposed in CI_SPECIFIC:
        support.add("d")
    return len(support) >= 2 and support != {"a"}


def decision_note(proposed: str, signal: dict[str, Any]) -> str:
    """The work note written before any problem state move."""
    lines = []
    if confirmed(proposed, signal):
        lines.append(f"Decision confirmed. Mechanism {proposed}.")
    else:
        lines.append(hold_line(RCA_UNCONFIRMED, ""))
    for key in ("a", "b", "c"):
        value = str(signal.get(key) or "") or "none"
        lines.append(f"Signal {key}: {value}.")
    lines.append(f"Signal d: {bool(signal.get('d'))}.")
    fired = signal.get("fired") or []
    shown = ", ".join(str(item) for item in fired) if fired else "none"
    lines.append(f"Fired: {shown}.")
    return "\n".join(lines)


def mechanism_from_note(text: str) -> str:
    """The mechanism recorded on a confirmed problem, or empty."""
    for line in text.splitlines():
        prefix = "Decision confirmed. Mechanism "
        if line.startswith(prefix):
            return line[len(prefix) :].strip().rstrip(".")
    return ""


def accepted_confirmation(text: str) -> str:
    """Mechanism id when this one journal entry is a confirmation. Otherwise empty.

    The entry may contain the decision line and the signal lines this build writes.
    Any other line, including incident prose in the same entry, rejects the entry.
    A history line is its own entry and does not erase a separate confirmation.
    """
    mechanism = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        found = _DECISION.fullmatch(line)
        if found:
            if mechanism:
                return ""
            candidate = found.group(1)
            if candidate not in PHRASES:
                return ""
            mechanism = candidate
            continue
        if _SIGNAL.fullmatch(line) or _FIRED.fullmatch(line):
            continue
        return ""
    return mechanism
