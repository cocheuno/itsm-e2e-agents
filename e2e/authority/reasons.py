"""Fixed hold reason codes. A hold uses one of these and no other."""

from __future__ import annotations

RCA_UNCONFIRMED = "rca_unconfirmed"
RFC_INCOMPLETE = "rfc_incomplete"
HIGH_RISK_NOT_DELEGATED = "high_risk_not_delegated"
EMERGENCY_NOT_DELEGATED = "emergency_not_delegated"
FIX_FAILED_NO_ALTERNATIVE = "fix_failed_no_alternative"
CRITERION_UNREADABLE = "criterion_unreadable"
OUTSIDE_APPROVED_WINDOW = "outside_approved_window"
OPEN_PRIORITY = "open_p1_p2"
BREAKER_OPEN = "breaker_open"
KILL_SWITCH = "kill_switch"
RESCHEDULE_LIMIT = "reschedule_limit"
AUTONOMY_CAP = "autonomy_cap"
ROLLBACK_FAILED = "rollback_failed"

HOLDS = (
    RCA_UNCONFIRMED,
    RFC_INCOMPLETE,
    HIGH_RISK_NOT_DELEGATED,
    EMERGENCY_NOT_DELEGATED,
    FIX_FAILED_NO_ALTERNATIVE,
    CRITERION_UNREADABLE,
    OUTSIDE_APPROVED_WINDOW,
    OPEN_PRIORITY,
    BREAKER_OPEN,
    KILL_SWITCH,
    RESCHEDULE_LIMIT,
    AUTONOMY_CAP,
    ROLLBACK_FAILED,
)


def interrupt_hold(kind: str) -> str:
    """The hold code for a change-graph stop. Any other stop is not this hold."""
    if kind == "rollback_failed":
        return ROLLBACK_FAILED
    return ""


def hold_line(code: str, evidence: str) -> str:
    """One work-note line. The code is from the fixed list."""
    if code not in HOLDS:
        raise ValueError("unknown hold reason")
    detail = " ".join(evidence.split())
    if detail:
        return f"Hold {code}. {detail}"
    return f"Hold {code}."
