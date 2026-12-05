"""Load config/policy.yaml. Decisions read limits from this file."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from e2e.errors import WorldError
from e2e.settings import repo_root

_REQUIRED = (
    "autonomy",
    "delegation",
    "risk_values",
    "lead_time_business_days",
    "freezes",
)


@lru_cache(maxsize=1)
def load_policy() -> dict[str, Any]:
    path = repo_root() / "config" / "policy.yaml"
    if not path.is_file():
        raise WorldError("policy.yaml was not found")
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise WorldError("policy.yaml was not a map")
    missing = [name for name in _REQUIRED if name not in loaded]
    if missing:
        raise WorldError("policy.yaml is missing " + ", ".join(missing))
    return loaded


def autonomy() -> dict[str, Any]:
    section = load_policy()["autonomy"]
    if not isinstance(section, dict):
        raise WorldError("policy autonomy was not a map")
    return section


def limit(name: str) -> int:
    value = autonomy()[name]
    if isinstance(value, bool) or not isinstance(value, int):
        raise WorldError(f"policy {name} is not an integer")
    return value


_approvals_override: bool | None = None


def set_approvals_enabled(value: bool | None) -> None:
    """A scenario overlay replaces the file for this process. None uses the file."""
    global _approvals_override
    _approvals_override = value


def approvals_enabled() -> bool:
    if _approvals_override is not None:
        return _approvals_override
    return bool(autonomy()["approvals_enabled"])
