"""Confirm a query field exists before the instance sees the query.

Practice users cannot read ``sys_dictionary``. An admin client loads it once
into this process. A later query on a field that was not in that load fails.
An empty load does not invent fields. ``incident.problem_id`` and
``kb_category.kb_knowledge_base`` are the two fields that are not on those tables.
"""

from __future__ import annotations

from typing import Any

from cm_agents.servicenow.client import ServiceNowClient, ServiceNowError

from e2e.errors import WorldError

# Longest match at the leftmost index. A shorter operator must not win inside a longer one.
_OPERATORS = (
    "DOES NOT CONTAIN",
    "NOT LIKE",
    "STARTSWITH",
    "ENDSWITH",
    "ISNOTEMPTY",
    "ISEMPTY",
    "BETWEEN",
    "INSTANCEOF",
    "VALCHANGES",
    "CHANGESFROM",
    "CHANGESTO",
    "RELATIVE",
    "DYNAMIC",
    "NSAMEAS",
    "SAMEAS",
    "GT_FIELD",
    "LT_FIELD",
    "GE_FIELD",
    "LE_FIELD",
    "NOT IN",
    "LIKE",
    "!=",
    ">=",
    "<=",
    "=",
    ">",
    "<",
    "IN",
)
_ORDER = ("ORDERBYDESC", "ORDERBYASC", "ORDERBY", "GROUPBY")

_READY = False
_FIELDS: dict[str, set[str]] = {}


def dictionary_ready() -> bool:
    return _READY


def clear_dictionary() -> None:
    """Drop the process cache. Tests use this. A live process loads it once."""
    global _READY, _FIELDS
    _READY = False
    _FIELDS = {}


def load_dictionary(
    tables: list[dict[str, Any]],
    elements: list[dict[str, Any]],
) -> None:
    """Install fields from already fetched rows. ``prime`` fetches them."""
    global _READY, _FIELDS
    by_name: dict[str, dict[str, Any]] = {}
    id_to_name: dict[str, str] = {}
    for row in tables:
        name = str(row.get("name") or "")
        sys_id = str(row.get("sys_id") or "")
        if not name:
            continue
        by_name[name] = row
        if len(sys_id) == 32:
            id_to_name[sys_id] = name
    owned: dict[str, set[str]] = {}
    for row in elements:
        table = str(row.get("name") or "")
        element = str(row.get("element") or "")
        if table and element:
            owned.setdefault(table, set()).add(element)

    def chain(name: str, seen: set[str]) -> set[str]:
        if name in seen or name not in by_name:
            return set()
        seen.add(name)
        found = set(owned.get(name, set()))
        parent = _parent_name(by_name[name], id_to_name)
        if parent:
            found |= chain(parent, seen)
        return found

    _FIELDS = {name: chain(name, set()) for name in by_name}
    _READY = True


def prime(client: ServiceNowClient) -> None:
    """Load every table's fields. A second call in this process does nothing."""
    if _READY:
        return
    try:
        tables = _pages(
            client,
            "sys_db_object",
            "",
            ["name", "super_class", "sys_id"],
        )
        elements = _pages(
            client,
            "sys_dictionary",
            "elementISNOTEMPTY",
            ["name", "element"],
        )
    except ServiceNowError:
        clear_dictionary()
        raise WorldError("sys_dictionary was not readable") from None
    if not tables or not elements:
        clear_dictionary()
        raise WorldError("sys_dictionary was not readable")
    load_dictionary(tables, elements)
    columns = sum(len(values) for values in _FIELDS.values())
    print(
        f"dictionary tables={len(_FIELDS)} columns={columns} "
        f"source_tables={len(tables)} source_columns={len(elements)}"
    )


def confirm_query(table: str, query: str | None) -> None:
    """Raise when ``query`` names a field this table does not have."""
    if not query:
        return
    if not _READY or table not in _FIELDS:
        raise WorldError("sys_dictionary was not readable")
    known = _FIELDS[table]
    for field in query_fields(query):
        if field not in known:
            raise WorldError(f"field {field} is not on {table}")


def query_fields(query: str) -> list[str]:
    """Field names used by an encoded query. The value is not returned."""
    found: list[str] = []
    for term in _terms(query):
        field = _field_of(term)
        if field and field not in found:
            found.append(field)
    return found


def _pages(
    client: ServiceNowClient, table: str, query: str, fields: list[str]
) -> list[dict[str, Any]]:
    """Read every visible row.

    The Table API can return fewer than the limit while later rows remain,
    because an ACL drops some of the window. Offset paging then stops early.
    The next page starts after the last sys_id instead.
    """
    wanted = list(fields)
    if "sys_id" not in wanted:
        wanted.append("sys_id")

    def fetch(last: str) -> list[dict[str, Any]]:
        parts = [query] if query else []
        if last:
            parts.append(f"sys_id>{last}")
        parts.append("ORDERBYsys_id")
        return ServiceNowClient.get_table(
            client,
            table,
            query="^".join(parts),
            fields=wanted,
            limit=1000,
            offset=0,
            display_value=False,
        )

    return _collect(fetch)


def _collect(fetch: Any, *, cap: int = 200000) -> list[dict[str, Any]]:
    """Call ``fetch(last_sys_id)`` until it returns no rows."""
    rows: list[dict[str, Any]] = []
    last = ""
    while len(rows) <= cap:
        page = fetch(last)
        if not page:
            return rows
        fresh = [row for row in page if str(row.get("sys_id") or "") > last]
        if not fresh:
            raise WorldError("sys_dictionary was not readable")
        rows.extend(fresh)
        last = str(fresh[-1].get("sys_id") or "")
    raise WorldError("sys_dictionary was not readable")


def _parent_name(row: dict[str, Any], id_to_name: dict[str, str]) -> str:
    raw = row.get("super_class")
    if isinstance(raw, dict):
        raw = raw.get("value") or ""
    text = str(raw or "")
    if len(text) == 32:
        return id_to_name.get(text, "")
    return text


def _terms(query: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    index = 0
    while index < len(query):
        # ^ORDERBY starts with ^OR. It is an order term, not an OR separator.
        if query.startswith("^NQ", index) or (
            query.startswith("^OR", index) and not query.startswith("^ORDERBY", index)
        ):
            parts.append("".join(buf))
            buf = []
            index += 3
            continue
        if query.startswith("^", index):
            parts.append("".join(buf))
            buf = []
            index += 1
            continue
        buf.append(query[index])
        index += 1
    parts.append("".join(buf))
    return parts


def _field_of(term: str) -> str:
    text = term.strip()
    while text.startswith("(") or text.endswith(")"):
        text = text.strip("()").strip()
    if not text:
        return ""
    for prefix in _ORDER:
        if text.startswith(prefix):
            rest = text[len(prefix) :].split(",")[0].strip()
            return rest.split(".", 1)[0]
    best: tuple[int, int] | None = None
    for operator in _OPERATORS:
        at = text.find(operator)
        if at <= 0:
            continue
        if best is None or at < best[0] or (at == best[0] and len(operator) > best[1]):
            best = (at, len(operator))
    if best is None:
        raise WorldError("query term was not understood")
    return text[: best[0]].strip().split(".", 1)[0]
