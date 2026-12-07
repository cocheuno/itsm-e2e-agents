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


def test_discover_probe_users_are_owned_and_other_probe_names_are_not() -> None:
    approver = "1" * 32
    incident = "2" * 32
    problem = "3" * 32
    membership = "4" * 32
    other = "5" * 32
    renamed = "6" * 32
    mentioned = "7" * 32
    client = _Fake(
        {
            ("sys_user", approver): {
                "sys_id": approver,
                "user_name": "syn.probe.approver",
                "first_name": "SYN-PROBE",
            },
            ("sys_user", incident): {
                "sys_id": incident,
                "user_name": "syn.probe.incident",
                "first_name": "SYN-PROBE",
            },
            ("sys_user", problem): {
                "sys_id": problem,
                "user_name": "syn.probe.problem",
                "first_name": "SYN-PROBE",
            },
            ("sys_user_grmember", membership): {"sys_id": membership, "user": approver},
            ("sys_user", other): {
                "sys_id": other,
                "user_name": "syn.probe.user",
                "first_name": "SYN-PROBE",
            },
            ("sys_user", renamed): {
                "sys_id": renamed,
                "user_name": "syn.probe.approver",
                "first_name": "Ada",
            },
            ("incident", mentioned): {
                "sys_id": mentioned,
                "short_description": "note syn.probe.approver",
            },
        }
    )
    delete_owned(
        client,
        "sys_user_grmember",
        [membership],
        parent=("sys_user", approver, ("user",)),
        manifest=set(),
    )
    assert delete_owned(client, "sys_user", [approver, incident, problem], manifest=set()) == 3
    for sys_id in (other, renamed, mentioned):
        table = "incident" if sys_id == mentioned else "sys_user"
        with pytest.raises(WorldError, match="delete refused"):
            delete_owned(client, table, [sys_id], manifest=set())
    assert client.deleted == [
        ("sys_user_grmember", membership),
        ("sys_user", approver),
        ("sys_user", incident),
        ("sys_user", problem),
    ]


def test_discover_probe_text_is_owned_and_a_mention_is_not() -> None:
    article = "a" * 32
    incident = "b" * 32
    journal = "c" * 32
    mentioned = "d" * 32
    correlation_only = "e" * 32
    client = _Fake(
        {
            ("kb_knowledge", article): {
                "sys_id": article,
                "short_description": "SYN-PROBE known error",
            },
            ("incident", incident): {
                "sys_id": incident,
                "short_description": "SYN-PROBE parent",
                "correlation_id": "SYN-PROBE-parent",
            },
            ("sys_journal_field", journal): {
                "sys_id": journal,
                "value": "SYN-PROBE assign",
            },
            ("incident", mentioned): {
                "sys_id": mentioned,
                "short_description": "note SYN-PROBE parent",
            },
            ("incident", correlation_only): {
                "sys_id": correlation_only,
                "correlation_id": "SYN-PROBE-approval",
            },
        }
    )
    assert (
        delete_owned(
            client,
            "kb_knowledge",
            [article],
            manifest=set(),
        )
        == 1
    )
    assert delete_owned(client, "incident", [incident], manifest=set()) == 1
    assert delete_owned(client, "sys_journal_field", [journal], manifest=set()) == 1
    for sys_id in (mentioned, correlation_only):
        with pytest.raises(WorldError, match="delete refused"):
            delete_owned(client, "incident", [sys_id], manifest=set())
    assert client.deleted == [
        ("kb_knowledge", article),
        ("incident", incident),
        ("sys_journal_field", journal),
    ]


def test_s02_and_affected_ci_threads_are_exact() -> None:
    s02 = "a" * 32
    affected = "b" * 32
    mentioned = "c" * 32
    short = "d" * 32
    client = _Fake(
        {
            ("change_request", s02): {
                "sys_id": s02,
                "correlation_id": "SYN-S02-eed18074",
            },
            ("change_request", affected): {
                "sys_id": affected,
                "correlation_id": "SYN-PROBE-CI-eed18074",
            },
            ("kb_category", mentioned): {
                "sys_id": mentioned,
                "label": "note SYN-S02-eed18074",
            },
            ("change_request", short): {
                "sys_id": short,
                "correlation_id": "SYN-S02-eed1807",
            },
        }
    )
    assert delete_owned(client, "change_request", [s02, affected], manifest=set()) == 2
    with pytest.raises(WorldError, match="delete refused"):
        delete_owned(client, "kb_category", [mentioned], manifest=set())
    with pytest.raises(WorldError, match="delete refused"):
        delete_owned(client, "change_request", [short], manifest=set())
    assert client.deleted == [("change_request", s02), ("change_request", affected)]


def test_change_scenario_threads_are_exact() -> None:
    owned = {
        "s02c": "SYN-S02C-eed18074",
        "s03": "SYN-S03-eed18074",
        "s04a": "SYN-S04A-eed18074",
        "s04b": "SYN-S04B-eed18074",
        "s05": "SYN-S05-eed18074",
        "s06": "SYN-S06-eed18074",
        "member": "SYN-S06-eed18074-syn-store-web",
        "s07": "SYN-S07-eed18074",
        "s08c": "SYN-S08C-eed18074",
        "s08i": "SYN-S08I-eed18074",
        "trigger": "SYN-SCN-S05-trigger",
    }
    refused = (
        "SYN-S03-eed1807",
        "SYN-S06-eed18074-other",
        "SYN-S06-eed18074-syn-store-",
        "SYN-S09-eed18074",
        "SYN-CHG-eed18074",
        "SYN-REL-eed18074",
        "SYN-SCN-S05-trigger-extra",
    )
    rows: dict[tuple[str, str], dict[str, str]] = {}
    ids: list[str] = []
    for index, correlation in enumerate(owned.values()):
        sys_id = f"{index + 1:032x}"[-32:]
        ids.append(sys_id)
        rows[("change_request", sys_id)] = {
            "sys_id": sys_id,
            "correlation_id": correlation,
        }
    mention = "a" * 32
    rows[("kb_category", mention)] = {
        "sys_id": mention,
        "label": "note SYN-S03-eed18074",
    }
    for index, correlation in enumerate(refused):
        sys_id = f"{index + 20:032x}"[-32:]
        rows[("change_request", sys_id)] = {
            "sys_id": sys_id,
            "correlation_id": correlation,
        }
    client = _Fake(rows)
    assert delete_owned(client, "change_request", ids, manifest=set()) == len(ids)
    with pytest.raises(WorldError, match="delete refused"):
        delete_owned(client, "kb_category", [mention], manifest=set())
    for key, row in rows.items():
        if row.get("correlation_id") in refused:
            with pytest.raises(WorldError, match="delete refused"):
                delete_owned(client, "change_request", [key[1]], manifest=set())
    assert len(client.deleted) == len(ids)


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
