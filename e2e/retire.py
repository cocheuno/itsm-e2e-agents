"""The only delete in this repository.

The caller passes sys_ids. Each row is read again. A row is deleted only when
it carries this build's marker or its sys_id is in a manifest. The markers are
``e2e-``, ``syn-e2e``, ``syne2e``, and ``u_syn_e2e``, plus an exact
``correlation_id`` for a change-repository live thread: ``SYN-S01-``,
``SYN-S02-``, ``SYN-S02C-``, ``SYN-S03-``, ``SYN-S04A-``, ``SYN-S04B-``,
``SYN-S05-``, ``SYN-S06-``, ``SYN-S07-``, ``SYN-S08C-``, or ``SYN-S08I-``
and 8 hex digits; a ``SYN-S06-`` thread plus ``-syn-store-`` and a CI slug;
``SYN-PROBE-CI-`` and 8 hex digits; or the exact trigger
``SYN-SCN-S05-trigger``. A mention of that thread in another field is not a
marker.
``SYN-PROBE`` text is not a marker. A discover user is owned only when
``user_name`` is ``syn.probe.approver``, ``syn.probe.incident``, or
``syn.probe.problem`` and ``first_name`` is ``SYN-PROBE``. A discover probe
record is owned only when ``short_description`` or ``value`` starts with
``SYN-PROBE`` and a space. A correlation of ``SYN-PROBE-approval`` is not
enough. A child row with no marker of its own is deleted only when its
parent was read again and is owned, and the child points at that parent. A
query result is not enough.
"""

from __future__ import annotations

import json
import re
from typing import Any

from cm_agents.data.update_xml import manifest_ids
from cm_agents.servicenow.client import ServiceNowClient, ServiceNowError

from e2e.errors import WorldError
from e2e.paths import manifest_path, repo_root

_MARKERS = ("e2e-", "syn-e2e", "syne2e", "u_syn_e2e")
# Exact correlation only. A mention in another field is not enough.
_OWNED_THREAD = re.compile(
    r"SYN-(?:"
    r"S01-[0-9a-f]{8}|S02-[0-9a-f]{8}|S02C-[0-9a-f]{8}|S03-[0-9a-f]{8}|"
    r"S04A-[0-9a-f]{8}|S04B-[0-9a-f]{8}|S05-[0-9a-f]{8}|"
    r"S06-[0-9a-f]{8}(?:-syn-store-[a-z0-9-]+)?|S07-[0-9a-f]{8}|"
    r"S08C-[0-9a-f]{8}|S08I-[0-9a-f]{8}|PROBE-CI-[0-9a-f]{8}|SCN-S05-trigger"
    r")\Z"
)
_DISCOVER_USERS = frozenset(
    {"syn.probe.approver", "syn.probe.incident", "syn.probe.problem"}
)
# Discover's own probe text. A mention later in the field is not enough.
_DISCOVER_PROBE_PREFIX = "SYN-PROBE "
_MANIFEST: set[str] | None = None
Parent = tuple[str, str, tuple[str, ...]]


def delete_owned(
    client: Any,
    table: str,
    sys_ids: list[str],
    *,
    parent: Parent | None = None,
    manifest: set[str] | None = None,
    ignore_missing: bool = True,
    ignore_forbidden: bool = False,
) -> int:
    """Delete these sys_ids or refuse. The refusal does not name a sys_id."""
    known = {item.lower() for item in manifest} if manifest is not None else _manifest()
    parent_row: dict[str, Any] | None = None
    parent_id = ""
    if parent is not None:
        parent_table, parent_id, _fields = parent
        parent_row = _read(client, parent_table, parent_id, ignore_missing=False)
        if parent_row is None or not _owned(parent_row, parent_id, known):
            raise WorldError(f"delete refused on {table}")
    removed = 0
    for sys_id in sys_ids:
        if len(sys_id) != 32:
            continue
        row = _read(client, table, sys_id, ignore_missing=ignore_missing)
        if row is None:
            continue
        owned = _owned(row, sys_id, known)
        if not owned and parent is not None and parent_row is not None:
            owned = _child_of(row, parent[2], parent_id)
        if not owned:
            raise WorldError(f"delete refused on {table}")
        try:
            _delete_record(client, table, sys_id)
        except ServiceNowError as exc:
            if exc.status_code == 404 and ignore_missing:
                continue
            if exc.status_code == 403 and ignore_forbidden:
                continue
            code = exc.status_code if exc.status_code is not None else "none"
            raise WorldError(f"delete {table} failed HTTP {code}") from None
        removed += 1
    return removed


def _delete_record(client: Any, table: str, sys_id: str) -> None:
    """Call the base delete. A checking client refuses ``delete_record`` on itself."""
    if isinstance(client, ServiceNowClient):
        ServiceNowClient.delete_record(client, table, sys_id)
        return
    client.delete_record(table, sys_id)


def _read(client: Any, table: str, sys_id: str, *, ignore_missing: bool) -> dict[str, Any] | None:
    if len(sys_id) != 32:
        return None
    try:
        row = client.get_record(table, sys_id)
    except ServiceNowError as exc:
        if exc.status_code == 404 and ignore_missing:
            return None
        code = exc.status_code if exc.status_code is not None else "none"
        raise WorldError(f"delete read {table} failed HTTP {code}") from None
    if not isinstance(row, dict):
        raise WorldError(f"delete refused on {table}")
    return row


def _owned(row: dict[str, Any], sys_id: str, manifest: set[str]) -> bool:
    if sys_id.lower() in manifest:
        return True
    correlation = row.get("correlation_id")
    if isinstance(correlation, str) and _OWNED_THREAD.fullmatch(correlation):
        return True
    if _discover_probe_user(row):
        return True
    if _discover_probe_record(row):
        return True
    return any(marker in _blob(row).lower() for marker in _MARKERS)


def _discover_probe_user(row: dict[str, Any]) -> bool:
    return (
        str(row.get("first_name") or "") == "SYN-PROBE"
        and str(row.get("user_name") or "") in _DISCOVER_USERS
    )


def _discover_probe_record(row: dict[str, Any]) -> bool:
    for field in ("short_description", "value"):
        text = row.get(field)
        if isinstance(text, str) and text.startswith(_DISCOVER_PROBE_PREFIX):
            return True
    return False


def _child_of(row: dict[str, Any], fields: tuple[str, ...], parent_id: str) -> bool:
    for field in fields:
        if _ref(row.get(field)) == parent_id:
            return True
    return False


def _ref(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("value") or "")
    return str(value or "")


def _blob(value: object) -> str:
    if isinstance(value, dict):
        return " ".join(_blob(item) for item in value.values())
    if isinstance(value, list):
        return " ".join(_blob(item) for item in value)
    return str(value or "")


def _manifest() -> set[str]:
    global _MANIFEST
    if _MANIFEST is not None:
        return _MANIFEST
    found: set[str] = set()
    change_manifest = (
        repo_root().parent / "ChangeManagementAgent" / "data" / "synthetic" / "manifest.json"
    )
    paths = [manifest_path(), change_manifest]
    for path in paths:
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        found |= manifest_ids(data)
        for bucket in ("documentation", "endpoint"):
            found |= _bucket(data.get(bucket))
    _MANIFEST = {item.lower() for item in found}
    return _MANIFEST


def _bucket(value: object) -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        for item in value.values():
            found |= _bucket(item)
        if value.get("sys_id"):
            found.add(str(value["sys_id"]).lower())
        return found
    if isinstance(value, list):
        for item in value:
            found |= _bucket(item)
        return found
    return found
