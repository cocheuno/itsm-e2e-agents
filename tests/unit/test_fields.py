"""A query names only fields the dictionary has for that table."""

from __future__ import annotations

import pytest

from e2e.errors import WorldError
from e2e.fields import (
    _collect,
    clear_dictionary,
    confirm_query,
    load_dictionary,
    query_fields,
)

_TASK = "a" * 32
_INCIDENT = "b" * 32
_CATEGORY = "c" * 32


def setup_function() -> None:
    clear_dictionary()
    load_dictionary(
        [
            {"name": "task", "sys_id": _TASK, "super_class": ""},
            {"name": "incident", "sys_id": _INCIDENT, "super_class": _TASK},
            {"name": "kb_category", "sys_id": _CATEGORY, "super_class": ""},
            {"name": "sysevent", "sys_id": "d" * 32, "super_class": ""},
        ],
        [
            {"name": "task", "element": "short_description"},
            {"name": "task", "element": "sys_id"},
            {"name": "task", "element": "active"},
            {"name": "task", "element": "priority"},
            {"name": "task", "element": "correlation_id"},
            {"name": "kb_category", "element": "parent_id"},
            {"name": "kb_category", "element": "label"},
            {"name": "sysevent", "element": "name"},
            {"name": "sysevent", "element": "processed"},
        ],
    )


def teardown_function() -> None:
    clear_dictionary()


def test_a_missing_field_fails_and_an_inherited_field_passes() -> None:
    confirm_query("incident", "short_descriptionSTARTSWITHE2E-")
    confirm_query("incident", "ORDERBYDESCsys_id")
    with pytest.raises(WorldError, match="sys_updated_on"):
        confirm_query("incident", "ORDERBYDESCsys_updated_on")
    confirm_query("kb_category", "parent_id.nameSTARTSWITHHow")
    with pytest.raises(WorldError, match="problem_id"):
        confirm_query("incident", "problem_idISEMPTY")
    with pytest.raises(WorldError, match="kb_knowledge_base"):
        confirm_query("kb_category", "kb_knowledge_base=abc")


def test_an_unloaded_table_fails_closed() -> None:
    with pytest.raises(WorldError, match="not readable"):
        confirm_query("cmdb_ci", "nameSTARTSWITHsyn-")
    clear_dictionary()
    with pytest.raises(WorldError, match="not readable"):
        confirm_query("incident", "sys_id=abc")


def test_grouped_query_fields_are_the_names_before_the_operator() -> None:
    query = (
        "active=true^priorityIN1,2^("
        "correlation_idSTARTSWITHSYN-INC-"
        "^ORcorrelation_idSTARTSWITHSYN-CHG-"
        ")"
    )
    assert query_fields(query) == ["active", "priority", "correlation_id"]
    confirm_query("incident", query)


def test_order_by_is_not_an_or_separator() -> None:
    query = "name=problem.ke_associated^processed>2026-11-30 17:00:04^ORDERBYDESCprocessed"
    assert query_fields(query) == ["name", "processed"]
    confirm_query("sysevent", query)
    assert query_fields("nameSTARTSWITHglide.build^ORname=glide.war") == ["name"]
    ordered = "sys_created_byINuser^sys_created_on>=2026-11-30 17:00:04^ORDERBYDESCsys_created_on"
    assert query_fields(ordered) == ["sys_created_by", "sys_created_on"]


def test_a_short_page_does_not_end_the_dictionary_read() -> None:
    served = {
        "": [
            {"sys_id": "a", "name": "task", "element": "active"},
            {"sys_id": "b", "name": "task", "element": "priority"},
        ],
        "b": [{"sys_id": "c", "name": "incident", "element": "caller_id"}],
        "c": [],
    }
    rows = _collect(lambda last: served[last])
    assert [row["element"] for row in rows] == ["active", "priority", "caller_id"]


def test_a_page_that_does_not_advance_is_unreadable() -> None:
    stuck = [{"sys_id": "a", "name": "task", "element": "active"}]
    with pytest.raises(WorldError, match="not readable"):
        _collect(lambda _last: stuck)
