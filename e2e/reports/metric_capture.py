"""Append each case's rows before that scenario deletes them.

The file is JSONL under reports/metrics. A run that dies keeps the lines
already written. ``e2e report metrics --from`` reads the file. This module
does not decide a metric.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from e2e.errors import WorldError
from e2e.settings import Settings

_TABLES = ("incidents", "problems", "articles", "changes", "decisions")
_path: Path | None = None
_display = ""


def set_metrics_path(folder: str | None) -> None:
    """Start a capture file, or turn the hook off.

    A directory is truncated to an empty ``run.jsonl``. None leaves the
    hook idle and does not delete a file already written.
    """
    global _path, _display
    if not folder:
        _path = None
        _display = ""
        return
    raw = Path(folder)
    path = raw if raw.suffix == ".jsonl" else raw / "run.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    _path = path
    _display = display_path(str(path))
    print(f"metrics file={_display}")


def metrics_file() -> str:
    """The capture path for this process, or empty when the hook is idle."""
    if _path is None:
        return ""
    return str(_path)


def display_path(source: str) -> str:
    """A repo-relative path. An absolute path outside the repo prints as a file name."""
    path = Path(source)
    if not path.is_absolute():
        return path.as_posix()
    try:
        relative = path.resolve().relative_to(Path.cwd().resolve())
    except ValueError:
        return path.name
    return relative.as_posix()


def capture_if_requested(settings: Settings, scenario: str) -> None:
    """Read the case, drop the seed, and append one line. Idle when no run asked."""
    if _path is None:
        return
    from e2e.reports.metrics import read_population

    store_case(scenario, drop_seed(read_population(settings)))


def note_capture_failure(exc: BaseException) -> None:
    """Print a capture failure and leave the scenario's own error in place."""
    if isinstance(exc, WorldError):
        print(f"metrics capture failed {exc}")
        return
    print("metrics capture failed")


def store_case(scenario: str, records: dict[str, Any]) -> None:
    """Append one already-read case. Does nothing when the hook is idle."""
    if _path is None:
        return
    tagged = _tag(records, scenario)
    for change in tagged["changes"]:
        change.pop("id", None)
    payload = {"scenario": scenario}
    payload.update(tagged)
    _append(payload)
    print(
        f"metrics captured {scenario} "
        f"problems={len(tagged['problems'])} changes={len(tagged['changes'])}"
    )


def drop_seed(records: dict[str, Any]) -> dict[str, Any]:
    """Remove the seeded history, the seeded known error, and its article.

    A deployment incident stays. Its correlation is a change thread, not a
    seeded history id.
    """
    from e2e.data.fixtures import seeded_incidents
    from e2e.data.ground_truth import problem_key

    seeded = {str(row["correlation_id"]) for row in seeded_incidents()}
    seed_key = problem_key("syn-store-cdn", "log_rotation_stopped")
    problems = []
    seed_numbers: set[str] = set()
    for row in records.get("problems") or []:
        if str(row.get("correlation") or "") == seed_key:
            seed_numbers.add(str(row.get("number") or ""))
            continue
        problems.append(row)
    incidents = [
        row
        for row in records.get("incidents") or []
        if str(row.get("correlation") or "") not in seeded
    ]
    articles = [
        row
        for row in records.get("articles") or []
        if str(row.get("problem") or "") not in seed_numbers
    ]
    return {
        "incidents": incidents,
        "problems": problems,
        "articles": articles,
        "changes": list(records.get("changes") or []),
        "decisions": list(records.get("decisions") or []),
    }


def load_capture(source: str) -> tuple[dict[str, Any], list[str]]:
    """Union the JSONL by record number. A torn last line is skipped."""
    path = Path(source)
    if not path.is_file():
        raise WorldError(f"metrics file is missing {source}")
    text = path.read_text(encoding="utf-8")
    if text.startswith("\ufeff"):
        text = text[1:]
    usable = [line for line in text.splitlines() if line.strip()]
    parsed: list[dict[str, Any]] = []
    skipped = False
    for index, line in enumerate(usable):
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            if index == len(usable) - 1:
                skipped = True
                continue
            raise WorldError("metrics file has a broken line") from None
        if not isinstance(item, dict):
            raise WorldError("metrics file has a line that is not an object")
        parsed.append(item)
    if skipped:
        print("metrics file skipped 1 incomplete line")
    return _union(parsed), _names(parsed)


def _append(payload: dict[str, Any]) -> None:
    if _path is None:
        return
    line = json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"
    with _path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def _tag(records: dict[str, Any], scenario: str) -> dict[str, list[dict[str, Any]]]:
    tagged: dict[str, list[dict[str, Any]]] = {}
    for key in _TABLES:
        copied = []
        for row in records.get(key) or []:
            item = dict(row)
            item["scenario"] = scenario
            if key == "problems":
                item["note_rows"] = [list(pair) for pair in item.get("note_rows") or []]
            copied.append(item)
        tagged[key] = copied
    return tagged


def _union(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    buckets: dict[str, list[dict[str, Any]]] = {key: [] for key in _TABLES}
    seen: dict[str, set[str]] = {key: set() for key in _TABLES}
    for item in items:
        for key in _TABLES:
            for row in item.get(key) or []:
                if not isinstance(row, dict):
                    continue
                identity = _identity(key, row)
                if identity in seen[key]:
                    continue
                seen[key].add(identity)
                buckets[key].append(row)
    return buckets


def _identity(key: str, row: dict[str, Any]) -> str:
    if key == "articles":
        return f"{row.get('scenario')}|{row.get('problem')}|{row.get('created_at')}"
    if key == "decisions":
        return f"{row.get('scenario')}|{row.get('number')}|{row.get('outcome')}"
    return f"{key}|{row.get('number') or ''}"


def _names(items: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for item in items:
        name = str(item.get("scenario") or "")
        if name and name not in names:
            names.append(name)
    return names
