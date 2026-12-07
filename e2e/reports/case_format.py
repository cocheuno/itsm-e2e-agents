"""Validate a case file against the classroom viewer format.

The viewer file has ``title``, an optional ``note``, and ``events``. A case
may also carry ``case_id`` and ``discrepancies``. Samples omit tags on some
inputs and omit checks on a rule that says the rules are unchanged.
"""

from __future__ import annotations

from typing import Any

_TOP = {"title", "note", "events", "case_id", "discrepancies"}
_EVENT = {
    "id",
    "lane",
    "kind",
    "title",
    "user",
    "when",
    "handoff_from",
    "inputs",
    "outputs",
    "rule",
}
_ITEM = {"label", "value", "tag"}
_RULE = {"name", "tag", "checks", "outcome"}
_CHECK = {"name", "result", "tag", "detail"}
_LANES = {"incident", "problem", "change", "approver", "world"}
_KINDS = {"action", "decision", "refusal", "world"}
_TAGS = {"servicenow", "code", "ai"}


def validate_case(payload: object) -> list[str]:
    """Empty when the file matches the format. Otherwise one line per miss."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["case is not an object"]
    for key in payload:
        if key not in _TOP:
            errors.append(f"unknown field {key}")
    title = payload.get("title")
    if not isinstance(title, str) or not title:
        errors.append("title is missing")
    _text(errors, payload, "note")
    _text(errors, payload, "case_id")
    if "discrepancies" in payload:
        items = payload["discrepancies"]
        if not isinstance(items, list) or any(not isinstance(item, str) for item in items):
            errors.append("discrepancies is not a list of text")
    events = payload.get("events")
    if not isinstance(events, list):
        errors.append("events is missing")
        return errors
    ids: list[str] = []
    for index, event in enumerate(events):
        ids.extend(_event(errors, index, event))
    seen: set[str] = set()
    for item in ids:
        if item in seen:
            errors.append(f"duplicate id {item}")
        seen.add(item)
    for event in events:
        if not isinstance(event, dict):
            continue
        ref = event.get("handoff_from")
        if isinstance(ref, str) and ref not in seen:
            errors.append(f"handoff_from {ref} is not an event")
    return errors


def _text(errors: list[str], payload: dict[str, Any], key: str) -> None:
    if key in payload and not isinstance(payload[key], str):
        errors.append(f"{key} is not text")


def _event(errors: list[str], index: int, event: object) -> list[str]:
    where = f"event {index + 1}"
    if not isinstance(event, dict):
        errors.append(f"{where} is not an object")
        return []
    for key in event:
        if key not in _EVENT:
            errors.append(f"{where} unknown field {key}")
    for key in ("id", "lane", "kind", "title"):
        if not isinstance(event.get(key), str) or not event.get(key):
            errors.append(f"{where} {key} is missing")
    for key in ("user", "when", "handoff_from"):
        _text(errors, event, key)
    if event.get("lane") not in _LANES:
        errors.append(f"{where} lane is not a viewer lane")
    if event.get("kind") not in _KINDS:
        errors.append(f"{where} kind is not a viewer kind")
    _items(errors, where, "inputs", event.get("inputs"))
    _items(errors, where, "outputs", event.get("outputs"))
    _rule(errors, where, event.get("rule"))
    ident = event.get("id")
    return [ident] if isinstance(ident, str) and ident else []


def _items(errors: list[str], where: str, key: str, value: object) -> None:
    if value is None:
        return
    if not isinstance(value, list):
        errors.append(f"{where} {key} is not a list")
        return
    for item in value:
        if not isinstance(item, dict):
            errors.append(f"{where} {key} item is not an object")
            continue
        for name in item:
            if name not in _ITEM:
                errors.append(f"{where} {key} unknown field {name}")
        if not isinstance(item.get("label"), str) or not isinstance(item.get("value"), str):
            errors.append(f"{where} {key} label or value is not text")
        _tag(errors, where, item.get("tag"))


def _rule(errors: list[str], where: str, value: object) -> None:
    if value is None:
        return
    if not isinstance(value, dict):
        errors.append(f"{where} rule is not an object")
        return
    for key in value:
        if key not in _RULE:
            errors.append(f"{where} rule unknown field {key}")
    for key in ("name", "outcome"):
        if key in value and not isinstance(value[key], str):
            errors.append(f"{where} rule {key} is not text")
    _tag(errors, where, value.get("tag"))
    checks = value.get("checks")
    if checks is None:
        return
    if not isinstance(checks, list):
        errors.append(f"{where} checks is not a list")
        return
    for check in checks:
        if not isinstance(check, dict):
            errors.append(f"{where} check is not an object")
            continue
        for key in check:
            if key not in _CHECK:
                errors.append(f"{where} check unknown field {key}")
        if not isinstance(check.get("name"), str) or not isinstance(check.get("result"), str):
            errors.append(f"{where} check name or result is not text")
        if "detail" in check and not isinstance(check["detail"], str):
            errors.append(f"{where} check detail is not text")
        _tag(errors, where, check.get("tag"))


def _tag(errors: list[str], where: str, value: object) -> None:
    if value is None:
        return
    if value not in _TAGS:
        errors.append(f"{where} tag is not servicenow, code, or ai")
