"""A live change whose plans belong to a different catalog entry is rejected.

The problem confirmation says log_rotation_stopped. The CI is syn-store-checkout,
class cmdb_ci_appl. The three plan fields are a real catalog row for another
mechanism. The authority must reject catalog_plans.
"""

from __future__ import annotations

import time
from typing import Any

from cm_agents.servicenow.client import ServiceNowError

from e2e.authority.change import apply, evaluate
from e2e.authority.root_cause import decision_note
from e2e.data.catalog import entries
from e2e.errors import WorldError
from e2e.instance import http_failure, open_client
from e2e.retire import delete_owned
from e2e.scenario_common import print_decision
from e2e.scenario_records import delete_scenario_threads
from e2e.settings import Settings

THREAD = "SYN-E2E-E2E-a11a11a1-CHG-1"
PROBLEM_KEY = "E2E-PROBE-plan-neg"
CI_NAME = "syn-store-checkout"
_FACTORS = (
    "service_criticality 0 (tier); impacted_services 1 (1); "
    "similar_change_failure_rate_12m 0 (none); change_caused_incidents_90d 0 (none); "
    "deployment_method 0 (automated); outside_maintenance_window 0 (inside); "
    "friday_evening_start 0 (no); plan_quality_failed_check 0 (0 checklist items failed); "
    "emergency 0 (normal)"
)


def reject_other_plan(settings: Settings) -> None:
    """Create the negative change, reject its approval row, read the comment, and delete."""
    _sweep(settings)
    change_id = ""
    try:
        change_id, _problem_id = _create(settings)
        _request_approval(settings, change_id)
        with open_client(
            settings, settings.sn_authority_user, settings.sn_authority_password
        ) as authority:
            decision = evaluate(
                authority,
                change_id,
                authority_user=settings.sn_authority_user,
                problem_user=settings.sn_problem_user,
                change_user=settings.sn_agent_user,
            )
            if decision.outcome != "reject" or decision.reason != "catalog_plans":
                raise WorldError(
                    "plan negative "
                    f"outcome={decision.outcome} reason={decision.reason or 'empty'}"
                )
            if "catalog_plans: fail" not in decision.comment:
                raise WorldError("plan negative comment missed catalog_plans")
            apply(authority, change_id, decision, settings.sn_authority_user)
        print_decision(settings, [THREAD], PROBLEM_KEY, "plan negative")
        print("plan negative outcome=reject reason=catalog_plans")
    finally:
        _sweep(settings)


def _request_approval(settings: Settings, change_id: str) -> None:
    """Move to Assess so the authority user has one requested row."""
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        try:
            agent.request(
                "PATCH",
                f"/api/sn_chg_rest/change/normal/{change_id}",
                json={"state": "-4"},
            )
        except ServiceNowError as exc:
            raise http_failure("plan negative assess", exc) from None
    with open_client(
        settings, settings.sn_authority_user, settings.sn_authority_password
    ) as authority:
        users = authority.get_table(
            "sys_user",
            query=f"user_name={settings.sn_authority_user}",
            fields=["sys_id"],
            limit=2,
        )
        if len(users) != 1:
            raise WorldError("plan negative authority user was not readable")
        user_id = str(users[0].get("sys_id") or "")
        deadline = time.time() + 60
        while time.time() < deadline:
            rows = authority.get_table(
                "sysapproval_approver",
                query=f"sysapproval={change_id}^state=requested^approver={user_id}",
                fields=["sys_id"],
                limit=5,
            )
            if len(rows) == 1:
                return
            time.sleep(3)
    raise WorldError("plan negative approval was not requested")


def _create(settings: Settings) -> tuple[str, str]:
    other = next(row for row in entries() if row["mechanism"] == "checkout_saturation")
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        ci_id = _one(admin, "cmdb_ci", f"name={CI_NAME}")
        group_id = _one(admin, "sys_user_group", "name=SYN Store DevOps")
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as agent:
        try:
            created = agent.request(
                "POST",
                "/api/sn_chg_rest/change/normal",
                json={
                    "short_description": "E2E-PROBE plan negative",
                    "correlation_id": THREAD,
                    "cmdb_ci": ci_id,
                },
            )
        except ServiceNowError as exc:
            raise http_failure("plan negative change", exc) from None
        change_id = _change_id(created)
        if len(change_id) != 32:
            raise WorldError("plan negative change was not created")
        agent.update_record(
            "change_request",
            change_id,
            {
                "type": "normal",
                "risk": "4",
                "impact": "3",
                "cmdb_ci": ci_id,
                "assignment_group": group_id,
                "start_date": "2026-11-11 01:00:00",
                "end_date": "2026-11-11 03:00:00",
                "implementation_plan": other["implementation_plan"],
                "backout_plan": other["backout_plan"],
                "test_plan": other["test_plan"],
            },
        )
        agent.update_record(
            "change_request",
            change_id,
            {"work_notes": f"[agent:risk] scored: low. {_FACTORS}"},
        )
        agent.update_record(
            "change_request",
            change_id,
            {"work_notes": "simulated now 2026-10-29 16:00:00 UTC"},
        )
        stored = agent.get_record(
            "change_request",
            change_id,
            fields=[
                "type",
                "risk",
                "impact",
                "cmdb_ci",
                "implementation_plan",
                "backout_plan",
                "test_plan",
            ],
        )
        for field in ("implementation_plan", "backout_plan", "test_plan"):
            if str(stored.get(field) or "") != str(other[field]):
                raise WorldError(f"plan negative {field} did not stick")
        if str(stored.get("risk") or "") != "4" or str(stored.get("type") or "") != "normal":
            raise WorldError("plan negative risk or type did not stick")
        if _ref(stored.get("cmdb_ci")) != ci_id:
            raise WorldError("plan negative CI did not stick")
    note = decision_note(
        "log_rotation_stopped",
        {
            "a": "log_rotation_stopped",
            "b": "log_rotation_stopped",
            "c": "",
            "d": False,
            "fired": [],
        },
    )
    with open_client(settings, settings.sn_problem_user, settings.sn_problem_password) as writer:
        problem = writer.create_record(
            "problem",
            {
                "short_description": "E2E-PROBE plan negative",
                "correlation_id": PROBLEM_KEY,
                "cmdb_ci": ci_id,
            },
        )
        problem_id = str(problem.get("sys_id") or "")
        if len(problem_id) != 32:
            raise WorldError("plan negative problem was not created")
        writer.update_record("problem", problem_id, {"work_notes": note})
        writer.update_record("problem", problem_id, {"rfc": change_id})
        linked = writer.get_record("problem", problem_id, fields=["rfc"])
        if _ref(linked.get("rfc")) != change_id:
            raise WorldError("plan negative problem link did not stick")
    return change_id, problem_id


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")


def _sweep(settings: Settings) -> None:
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        rows = admin.get_table(
            "problem",
            query=f"correlation_id={PROBLEM_KEY}",
            fields=["sys_id"],
            limit=5,
        )
        delete_owned(admin, "problem", [str(row.get("sys_id") or "") for row in rows])
        delete_scenario_threads(admin, [THREAD])


def _one(client: Any, table: str, query: str) -> str:
    rows = client.get_table(table, query=query, fields=["sys_id"], limit=2)
    if len(rows) != 1:
        raise WorldError(f"plan negative {table} rows={len(rows)}")
    return str(rows[0].get("sys_id") or "")


def _change_id(payload: dict[str, Any]) -> str:
    result = payload.get("result")
    if not isinstance(result, dict):
        return ""
    value = result.get("sys_id")
    if isinstance(value, dict):
        value = value.get("value")
    text = str(value or "")
    return text if len(text) == 32 else ""
