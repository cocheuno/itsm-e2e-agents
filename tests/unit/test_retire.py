"""Deletes name sys_ids and read the row again before removing it."""

from __future__ import annotations

from pathlib import Path

import pytest
from cm_agents.servicenow.client import ServiceNowError

from e2e.errors import WorldError
from e2e.retire import delete_owned


class _Fake:
    def __init__(self, rows: dict[tuple[str, str], dict[str, str]]) -> None:
        self.rows = rows
        self.deleted: list[tuple[str, str]] = []

    def get_record(
        self, table: str, sys_id: str, fields: list[str] | None = None
    ) -> dict[str, str]:
        key = (table, sys_id)
        if key not in self.rows:
            raise ServiceNowError("missing", 404)
        return dict(self.rows[key])

    def delete_record(self, table: str, sys_id: str) -> None:
        self.deleted.append((table, sys_id))


def test_an_unmarked_category_is_refused() -> None:
    sys_id = "c" * 32
    client = _Fake(
        {("kb_category", sys_id): {"sys_id": sys_id, "label": "How To", "value": "howto"}}
    )
    with pytest.raises(WorldError, match="delete refused on kb_category"):
        delete_owned(client, "kb_category", [sys_id], manifest=set())
    assert client.deleted == []


def test_a_marked_row_and_a_child_of_an_owned_parent_are_deleted() -> None:
    incident = "d" * 32
    change = "e" * 32
    child = "f" * 32
    client = _Fake(
        {
            ("incident", incident): {"sys_id": incident, "correlation_id": "E2E-INC-1"},
            ("change_request", change): {
                "sys_id": change,
                "correlation_id": "SYN-E2E-E2E-a11a11a1-CHG-1",
            },
            ("sysapproval_approver", child): {"sys_id": child, "sysapproval": change},
        }
    )
    assert delete_owned(client, "incident", [incident], manifest=set()) == 1
    delete_owned(
        client,
        "sysapproval_approver",
        [child],
        parent=("change_request", change, ("sysapproval",)),
        manifest=set(),
    )
    assert client.deleted == [("incident", incident), ("sysapproval_approver", child)]


def test_a_child_of_an_unmarked_parent_is_refused() -> None:
    parent = "a" * 32
    article = "b" * 32
    client = _Fake(
        {
            ("kb_category", parent): {"sys_id": parent, "label": "How To"},
            ("kb_knowledge", article): {
                "sys_id": article,
                "kb_category": parent,
                "short_description": "VPN",
            },
        }
    )
    with pytest.raises(WorldError, match="delete refused"):
        delete_owned(
            client,
            "kb_knowledge",
            [article],
            parent=("kb_category", parent, ("kb_category",)),
            manifest=set(),
        )
    assert client.deleted == []


def test_a_manifest_sys_id_is_owned() -> None:
    sys_id = "1" * 32
    client = _Fake({("kb_category", sys_id): {"sys_id": sys_id, "label": "How To"}})
    delete_owned(client, "kb_category", [sys_id], manifest={sys_id.upper()})
    assert client.deleted == [("kb_category", sys_id)]


def test_an_s01_thread_is_owned_and_a_mention_is_not() -> None:
    change = "e" * 32
    task = "f" * 32
    mentioned = "a" * 32
    probe = "b" * 32
    short = "c" * 32
    client = _Fake(
        {
            ("change_request", change): {
                "sys_id": change,
                "correlation_id": "SYN-S01-eed18074",
            },
            ("change_task", task): {"sys_id": task, "change_request": change},
            ("kb_category", mentioned): {
                "sys_id": mentioned,
                "label": "note SYN-S01-eed18074",
            },
            ("incident", probe): {
                "sys_id": probe,
                "correlation_id": "SYN-PROBE-approval",
            },
            ("change_request", short): {
                "sys_id": short,
                "correlation_id": "SYN-S01-eed1807",
            },
        }
    )
    delete_owned(
        client,
        "change_task",
        [task],
        parent=("change_request", change, ("change_request",)),
        manifest=set(),
    )
    assert delete_owned(client, "change_request", [change], manifest=set()) == 1
    with pytest.raises(WorldError, match="delete refused"):
        delete_owned(client, "kb_category", [mentioned], manifest=set())
    with pytest.raises(WorldError, match="delete refused"):
        delete_owned(client, "incident", [probe], manifest=set())
    with pytest.raises(WorldError, match="delete refused"):
        delete_owned(client, "change_request", [short], manifest=set())
    assert client.deleted == [("change_task", task), ("change_request", change)]


def test_s01_cleanup_uses_the_helper() -> None:
    root = Path(__file__).resolve().parents[2]
    text = (root / "tests" / "live" / "s01_gate.py").read_text(encoding="utf-8")
    assert "delete_owned(" in text
    assert "delete_owned_change(" in text
    assert "_delete_one" not in text
    assert "_delete_change_children" not in text


def test_delete_record_is_called_only_from_the_helper() -> None:
    root = Path(__file__).resolve().parents[2]
    needle = ".delete" + "_record("
    offenders: list[str] = []
    for base in (root / "e2e", root / "tests"):
        for path in base.rglob("*.py"):
            if path.name == "retire.py" or "__pycache__" in path.parts:
                continue
            if needle in path.read_text(encoding="utf-8"):
                offenders.append(path.name)
    assert offenders == []
