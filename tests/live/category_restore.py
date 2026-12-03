"""Compare the two restored categories with the deleted-record history.

How To and Service Design Package were deleted by a query on a field that is
not on kb_category, then inserted again with their original sys_ids. This
reads sys_audit_delete and sys_audit, reports every content field that still
differs, and puts back a kb_knowledge.kb_category or kb_category.parent_id
that was cleared when the row was deleted.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

from cm_agents.servicenow.client import ServiceNowError

from e2e.errors import WorldError
from e2e.instance import open_client
from e2e.settings import Settings

# Original sys_ids. The delete-history rows are the ones recorded for that delete.
CATEGORIES = (
    ("How To", "98e877cbff0221009b20ffffffffff6b", "b18dbdebc3b05710aef2be1d050131fa"),
    (
        "Service Design Package",
        "bfc25ba393a4320028517a75e57ffbe9",
        "7d8dfdebc3b05710aef2be1d05013118",
    ),
)
_SKIP = {
    "sys_id",
    "sys_mod_count",
    "sys_updated_on",
    "sys_updated_by",
    "sys_created_on",
    "sys_created_by",
    "sys_class_name",
    "sys_tags",
    "sys_package",
    "sys_scope",
    "sys_policy",
    "sys_domain",
    "sys_domain_path",
    "sys_update_name",
    "sys_name",
}


def verify_categories(settings: Settings) -> None:
    """Print the comparison and restore lost references. Do not delete a category."""
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        for label, sys_id, delete_id in CATEGORIES:
            _one(admin, label, sys_id, delete_id)


def _one(admin: Any, label: str, sys_id: str, delete_id: str) -> None:
    current = admin.get_record("kb_category", sys_id)
    payload = _payload(admin, delete_id)
    deleted = _xml_fields(payload)
    if not deleted:
        raise WorldError(f"category {label} delete history was not readable")
    differ = _differences(deleted, current)
    restored: list[str] = []
    if differ:
        admin.update_record("kb_category", sys_id, {field: deleted[field] for field in differ})
        current = admin.get_record("kb_category", sys_id)
        still = _differences(deleted, current)
        restored = [field for field in differ if field not in still]
        if still:
            raise WorldError(f"category {label} fields still differ " + ",".join(still))
    articles, articles_restored = _references(
        admin,
        table="kb_knowledge",
        field="kb_category",
        category_id=sys_id,
    )
    children, children_restored = _references(
        admin,
        table="kb_category",
        field="parent_id",
        category_id=sys_id,
    )
    print(
        f"category {label} content_fields={len(deleted) - len(_system(deleted))} "
        f"differed={len(differ)} restored_fields={len(restored)} "
        f"articles={articles} articles_restored={articles_restored} "
        f"child_categories={children} children_restored={children_restored}"
    )
    if differ:
        print(f"category {label} restored " + ",".join(restored))


def _payload(admin: Any, delete_id: str) -> str:
    try:
        row = admin.get_record("sys_audit_delete", delete_id)
    except ServiceNowError as exc:
        code = exc.status_code if exc.status_code is not None else "none"
        raise WorldError(f"category delete history failed HTTP {code}") from None
    return str(row.get("payload") or "")


def _xml_fields(payload: str) -> dict[str, str]:
    text = payload.strip()
    if not text:
        return {}
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return {}
    found: dict[str, str] = {}
    nodes = list(root) if root.tag != "record_update" else list(root[0]) if len(root) else []
    if root.tag not in {"record_update"}:
        nodes = list(root)
    for node in nodes:
        if list(node):
            continue
        found[node.tag] = (node.text or "").strip()
    return found


def _differences(deleted: dict[str, str], current: dict[str, Any]) -> list[str]:
    differ: list[str] = []
    for field, old in deleted.items():
        if field in _SKIP or field.startswith("sys_"):
            continue
        if _norm(old) != _norm(current.get(field)):
            differ.append(field)
    return differ


def _system(deleted: dict[str, str]) -> list[str]:
    return [field for field in deleted if field in _SKIP or field.startswith("sys_")]


def _references(admin: Any, *, table: str, field: str, category_id: str) -> tuple[int, int]:
    """Return how many rows point at the category now, and how many were put back."""
    try:
        audited = admin.get_records(
            "sys_audit",
            query=f"tablename={table}^fieldname={field}^oldvalue={category_id}",
            fields=["documentkey", "oldvalue", "newvalue"],
            page_size=200,
            max_records=400,
        )
    except ServiceNowError as exc:
        code = exc.status_code if exc.status_code is not None else "none"
        raise WorldError(f"category reference audit failed HTTP {code}") from None
    cleared: set[str] = set()
    for row in audited:
        document = str(row.get("documentkey") or "")
        if len(document) != 32 or document == category_id:
            continue
        new_value = _norm(row.get("newvalue"))
        if new_value in {"", category_id}:
            cleared.add(document)
    restored = 0
    for document in sorted(cleared):
        try:
            current = admin.get_record(table, document, fields=["sys_id", field])
        except ServiceNowError:
            continue
        current_value = _norm(current.get(field))
        if current_value == category_id:
            continue
        if current_value:
            print(f"category reference on {table} points elsewhere")
            continue
        admin.update_record(table, document, {field: category_id})
        checked = admin.get_record(table, document, fields=[field])
        if _norm(checked.get(field)) != category_id:
            raise WorldError(f"category reference on {table} did not stick")
        restored += 1
    current_rows = admin.get_table(
        table,
        query=f"{field}={category_id}",
        fields=["sys_id"],
        limit=200,
    )
    return len(current_rows), restored


def _norm(value: object) -> str:
    if isinstance(value, dict):
        value = value.get("value") or ""
    return str(value or "").strip()
