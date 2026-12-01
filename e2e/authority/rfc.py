"""Fill an intake gap from the problem and the fix catalog only."""

from __future__ import annotations

from typing import Any

from e2e.contracts import FixCatalogEntry

_PLAN_FIELDS = ("justification", "implementation_plan", "backout_plan", "test_plan")


def completion_patch(
    gaps: list[str],
    *,
    problem_number: str,
    ci_name: str,
    catalog: FixCatalogEntry,
) -> dict[str, str] | None:
    """Return the request fields that close every gap, or None when one cannot."""
    if not gaps:
        return {}
    patch: dict[str, str] = {}
    for gap in gaps:
        filled = _one(gap, problem_number=problem_number, ci_name=ci_name, catalog=catalog)
        if filled is None:
            return None
        patch.update(filled)
    return patch


def _one(
    gap: str,
    *,
    problem_number: str,
    ci_name: str,
    catalog: FixCatalogEntry,
) -> dict[str, str] | None:
    if gap == "justification is missing" and problem_number:
        return {"justification": f"Problem {problem_number}. {catalog.title}"}
    if gap == "implementation_plan is missing":
        return {"implementation_plan": catalog.implementation_plan}
    if gap == "backout_plan is missing":
        return {"backout_plan": catalog.backout_plan}
    if gap == "test_plan is missing":
        return {"test_plan": catalog.test_plan}
    if gap == "standard template name is missing" and catalog.standard_template:
        return {"template": catalog.standard_template}
    if gap == "affected CI is missing" and ci_name:
        return {"cis": ci_name}
    if gap == "assignment group is missing":
        return None
    if gap in {f"{field} is missing" for field in _PLAN_FIELDS}:
        return None
    return None


def gaps_from_journal(lines: list[str]) -> list[str]:
    """The intake agent's gap note, split on the semicolons it writes."""
    for line in lines:
        marker = "[agent:intake] gaps:"
        if marker in line:
            reason = line.split(marker, 1)[1].strip()
            return [part.strip() for part in reason.split(";") if part.strip()]
    return []


def problem_fields(problem: dict[str, Any], ci_name: str) -> tuple[str, str]:
    return str(problem.get("number") or ""), ci_name
