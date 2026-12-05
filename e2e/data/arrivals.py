"""Arrivals the seed does not load. The simulated clock decides which ones are due."""

from __future__ import annotations

from datetime import datetime

from cm_agents.data.import_time import UTC

from e2e.data.fixtures import build_incidents
from e2e.data.world import MARKER

E01_SHORT = (
    "Shoppers see a timeout when the application cannot write "
    "because there is no rotation of logs"
)
E01_DESCRIPTION = (
    "Larkspur Outfitters incident. Log rotation stopped. The log directory filled."
)
E01_OPENED = "2026-10-24 15:30:00"


def e01_arrival() -> dict[str, str]:
    """One new incident for the seeded CDN known error. It is not in the seed."""
    return {
        "correlation_id": f"{MARKER}INC-E01-ARR-001",
        "cmdb_ci": "syn-store-cdn",
        "short_description": E01_SHORT,
        "description": E01_DESCRIPTION,
        "opened_at": E01_OPENED,
        "scenario": "E01",
        "state": "1",
        "impact": "3",
        "urgency": "3",
        "category": _category("syn-store-cdn"),
        "close_code": "",
        "close_notes": "",
        "notes": "",
    }


def e03_arrival() -> dict[str, str]:
    """One open P1 on the tier-1 web store. It is not in the seed and not in due_arrivals."""
    return {
        "correlation_id": f"{MARKER}INC-E03-ARR-001",
        "cmdb_ci": "syn-store-web",
        "short_description": "Shoppers cannot finish checkout because the queue is saturated",
        "description": "Larkspur Outfitters incident. The checkout queue is saturated.",
        "opened_at": "2026-10-24 18:00:00",
        "scenario": "E03",
        "state": "1",
        "impact": "1",
        "urgency": "1",
        "priority": "1",
        "category": _category("syn-store-web"),
        "close_code": "",
        "close_notes": "",
        "notes": "",
    }


def due_arrivals(moment: datetime) -> list[dict]:
    """E02 rows, then the E01 arrival, whose opened time is at or before the clock."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    due: list[dict] = []
    for row in build_incidents():
        if row["history"] or row["scenario"] != "E02":
            continue
        if _opened(str(row["opened_at"])) <= moment:
            due.append(row)
    arrival = e01_arrival()
    if _opened(arrival["opened_at"]) <= moment:
        due.append(arrival)
    due.sort(key=lambda row: (str(row["opened_at"]), str(row["correlation_id"])))
    return due


def _opened(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)


def _category(ci: str) -> str:
    """The incident category for this CI class. The import row requires it."""
    from e2e.data.fixtures import change_world
    from e2e.data.world import category_for_class

    _changes, index = change_world()
    info = index.get(ci)
    if info is None:
        raise ValueError(f"{ci} is not in the change-world CI index")
    category = category_for_class(info["ci_class"])
    if not category:
        raise ValueError(f"{ci} class {info['ci_class']} has no category")
    return category
