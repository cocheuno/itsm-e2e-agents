"""The exporter builds a viewer file from recorded evidence. It does not call ServiceNow."""

import json
import re
from pathlib import Path

from e2e.reports.case_export import build_case, export_if_requested, set_export_dir
from e2e.reports.case_format import validate_case

_CAUSE = "\n".join(
    [
        "Decision confirmed. Mechanism log_rotation_stopped.",
        "Signal a: log_rotation_stopped.",
        "Signal b: log_rotation_stopped.",
        "Signal c: none.",
        "Signal d: False.",
        "Fired: a, b.",
    ]
)
_COMMENT = "\n".join(
    [
        "linked_problem: pass",
        "catalog_plans: pass",
        "risk_impact: pass",
        "plan_quality: pass",
        "conflict_freeze_lead: fail",
        "open_priority: pass",
        "autonomy_limits: pass",
        "kill_switch_breaker: fail",
        "outcome: hold",
    ]
)
_HOLD = "Hold breaker_open. CHG9 closed unsuccessful. The window ends 2026-12-21 01:30:58."
_CRITERIA = [
    "Linked problem",
    "Catalog plans",
    "Risk and impact",
    "Plan quality",
    "Conflict, freeze, and lead time",
    "Open priority 1 or 2",
    "Autonomy limits",
    "Kill switch and breaker",
]


def _bundle() -> dict[str, object]:
    return {
        "scenario": "E02",
        "incidents": [
            {
                "kind": "arrival",
                "number": "INC100",
                "short_description": "Checkout pages time out",
                "description": "The log directory is full.",
                "opened_at": "2026-10-20 16:00:00",
                "user": "syn.svc.incident_agent",
                "ci": "syn-store-checkout",
            }
        ],
        "history": {
            "numbers": ["INC001"],
            "when": "2026-10-20 16:05:00",
            "user": "syn.svc.problem_agent",
        },
        "problems": [
            {
                "number": "PRB100",
                "when": "2026-10-20 16:10:00",
                "user": "syn.svc.problem_agent",
                "ci": "syn-store-checkout",
                "incident": "INC100",
            }
        ],
        "notes": [
            {
                "record": "PRB100",
                "when": "2026-10-20 16:20:00",
                "user": "syn.svc.problem_agent",
                "value": _CAUSE,
            },
            {
                "record": "PRB100",
                "when": "2026-10-20 16:40:00",
                "user": "syn.svc.problem_agent",
                "value": _HOLD,
            },
        ],
        "changes": [
            {
                "number": "CHG100",
                "when": "2026-10-20 16:30:00",
                "user": "a" * 32,
                "state": "-3",
                "change_type": "normal",
                "problem": "PRB100",
            }
        ],
        "approvals": [
            {
                "change": "CHG100",
                "problem": "PRB100",
                "state": "requested",
                "when": "2026-10-20 16:35:00",
                "user": "syn.svc.change_authority",
                "comments": _COMMENT,
            }
        ],
        "incident_audit": [
            {
                "ticket": "INC100",
                "tool": "resolve_incident",
                "outcome": "refused",
                "reasoning": "see https://dev12345.service-now.com/nav",
            }
        ],
        "change_audit": [
            {
                "thread_id": "E2E-abcd1234",
                "agent": "rca",
                "action": "propose",
                "outcome": "invalid",
                "tokens": 40,
                "record": "E2E-abcd1234",
            },
            {
                "thread_id": "SYN-E2E-E2E-abcd1234-CHG-1",
                "agent": "authority",
                "action": "approve",
                "outcome": "approved",
                "tokens": 0,
                "record": "CHG100",
            },
        ],
    }


def test_recorded_evidence_keeps_servicenow_and_names_the_disagreement() -> None:
    payload = build_case(_bundle())
    assert validate_case(payload) == []
    assert payload["discrepancies"] == [
        "proposal: log says invalid; ServiceNow says log_rotation_stopped",
        "approval: log says approved; ServiceNow says hold",
    ]
    text = json.dumps(payload)
    assert "dev12345.service-now.com" not in text
    assert not re.search(r"\b[0-9a-f]{32}\b", text)
    assert "a" * 32 not in text
    refused = next(
        event for event in payload["events"] if event["title"] == "A write was refused"
    )
    descriptions = [
        item["value"]
        for item in refused.get("inputs", [])
        if item["label"] == "Description"
    ]
    assert descriptions == ["The log directory is full."]
    assert all(
        item["tag"] == "servicenow"
        for item in refused["inputs"]
        if item["label"] == "Description"
    )
    titles = [event["title"] for event in payload["events"]]
    assert "The approver approves the change" not in titles
    assert "A write was refused" in titles
    approval = next(event for event in payload["events"] if event["lane"] == "approver")
    assert approval["kind"] == "refusal"
    assert approval["title"] == "The approver holds the change"
    assert [check["name"] for check in approval["rule"]["checks"]] == _CRITERIA
    assert all(check["tag"] == "servicenow" for check in approval["rule"]["checks"])
    assert any(item["value"] == _HOLD for item in approval["outputs"])
    cause = next(
        event for event in payload["events"] if event["title"] == "The root cause is decided"
    )
    assert [check["name"] for check in cause["rule"]["checks"]] == [
        "Incident text",
        "Opening schedule",
        "A change followed by more incidents",
        "Incident rate",
    ]
    assert [check["result"] for check in cause["rule"]["checks"]] == [
        "pass",
        "pass",
        "not evaluated",
        "not evaluated",
    ]
    assert all(check["tag"] == "code" for check in cause["rule"]["checks"])
    assert any(
        item["tag"] == "ai" and item["value"] == "log_rotation_stopped"
        for item in cause["outputs"]
    )
    proposal = next(
        event for event in payload["events"] if event["title"] == "A mechanism is proposed"
    )
    assert proposal["kind"] == "refusal"
    assert any(
        item["tag"] == "code" and item["value"] == "Reply was not a mechanism"
        for item in proposal["outputs"]
    )
    assert any(item["tag"] == "code" and item["label"] == "Tokens" for item in proposal["outputs"])
    assert "Reply accepted" not in text
    refused = next(
        event for event in payload["events"] if event["title"] == "A write was refused"
    )
    assert refused["kind"] == "refusal"
    assert all(
        "service-now.com" not in item["value"] for item in refused.get("outputs", [])
    )


def test_the_exporter_does_not_name_the_admin_account() -> None:
    root = Path(__file__).resolve().parents[2] / "e2e" / "reports"
    for name in ("case_export.py", "read.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "sn_admin_user" not in text
        assert "sn_admin_password" not in text


def test_export_is_idle_until_a_run_asks_for_it() -> None:
    set_export_dir(None)
    export_if_requested(None, "E02")  # type: ignore[arg-type]
