"""Root-cause authority. The model proposes a mechanism. This module decides."""

from __future__ import annotations

from typing import Any

from e2e.authority.reasons import RCA_UNCONFIRMED, hold_line
from e2e.data.world import CI_SPECIFIC, PHRASES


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
