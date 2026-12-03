"""S01 for this build: the change repository's live test, then its own delete.

This does not run `cm-agents scenario run`. That command's clean-up deletes
every non-seed SYN- change and incident, including the other project's.
The thread id is parsed from the test output and from rows created during
the run. Only an exact SYN-S01-<8 hex> thread that was not already present
is deleted through ``delete_owned``. The change repository's delete helpers
are not called. Those helpers call ``delete_record`` on the client.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

THREAD = re.compile(r"SYN-S01-[0-9a-f]{8}")
OTHER = "SYN-E2E-2026"
ARTICLE = "[SYN-E2E-20261120-0256-P01]"
_SEED = {"incidents": 101, "problems": 1, "articles": 1, "changes": 0}


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    change = root.parent / "ChangeManagementAgent"
    venv = Path(os.environ["LOCALAPPDATA"]) / "venvs" / "ChangeManagementAgent"
    python = venv / "Scripts" / "python.exe"
    if not python.is_file() or not (change / "tests" / "live" / "test_s01.py").is_file():
        print("change repository S01 test is not available", file=sys.stderr)
        return 2
    sys.path.insert(0, str(change))
    sys.path.insert(1, str(root))
    _drop_cm_agents()
    from e2e.counts import format_counts, snapshot
    from e2e.errors import WorldError
    from e2e.instance import open_client
    from e2e.settings import load_settings

    settings = load_settings()
    before_threads = _threads(settings)
    before_other = _other_counts(settings)
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        before_counts = snapshot(admin)
    print(f"s01 before {format_counts(before_counts)}")
    print(
        "s01 other-project before"
        f" incidents={before_other[0]} problems={before_other[1]}"
        f" changes={before_other[2]} articles={before_other[3]}"
    )
    if not _seed_counts(before_counts, "before"):
        return 1
    env = os.environ.copy()
    env["PYTHONPATH"] = str(change)
    env["UV_PROJECT_ENVIRONMENT"] = str(venv)
    proc = subprocess.run(
        [str(python), "-m", "pytest", "-m", "live", "tests/live/test_s01.py", "-q", "-s"],
        cwd=change,
        env=env,
        capture_output=True,
        text=True,
    )
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    printed = set(THREAD.findall(proc.stdout + "\n" + proc.stderr))
    created = set(_threads(settings)) - set(before_threads)
    targets = sorted(item for item in printed | created if item not in before_threads)
    try:
        _delete(settings, targets)
    except WorldError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    after_other = _other_counts(settings)
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        after_counts = snapshot(admin)
    print(f"s01 after {format_counts(after_counts)}")
    print(
        "s01 other-project"
        f" incidents={after_other[0]} problems={after_other[1]}"
        f" changes={after_other[2]} articles={after_other[3]}"
    )
    if before_other != after_other:
        print("other project counts changed", file=sys.stderr)
        return 1
    if _threads(settings) & set(targets):
        print("s01 thread still present", file=sys.stderr)
        return 1
    if proc.returncode != 0:
        return proc.returncode
    if not targets:
        print("s01 passed without a new thread id", file=sys.stderr)
        return 1
    if not _seed_counts(after_counts, "after"):
        return 1
    if after_counts != before_counts:
        print("e2e counts changed", file=sys.stderr)
        return 1
    print(f"s01 deleted threads={len(targets)}")
    return 0


def _seed_counts(counts: dict[str, Any], label: str) -> bool:
    bad = [
        f"{key}={counts.get(key)}"
        for key, expected in _SEED.items()
        if counts.get(key) != expected
    ]
    if not bad:
        return True
    print(f"s01 {label} {' '.join(bad)}", file=sys.stderr)
    return False


def _drop_cm_agents() -> None:
    for name in list(sys.modules):
        if name == "cm_agents" or name.startswith("cm_agents."):
            del sys.modules[name]


def _threads(settings: Any) -> set[str]:
    from e2e.instance import open_client

    found: set[str] = set()
    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        for table in ("change_request", "incident"):
            rows = admin.get_records(
                table,
                query="correlation_idSTARTSWITHSYN-S01-",
                fields=["correlation_id"],
                page_size=50,
                max_records=50,
            )
            for row in rows:
                correlation = str(row.get("correlation_id") or "")
                if THREAD.fullmatch(correlation):
                    found.add(correlation)
    return found


def _other_counts(settings: Any) -> tuple[int, int, int, int]:
    from e2e.instance import open_client

    with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
        incidents = admin.count("incident", f"correlation_idSTARTSWITH{OTHER}")
        problems = admin.count("problem", f"correlation_idSTARTSWITH{OTHER}")
        changes = admin.count("change_request", f"correlation_idSTARTSWITH{OTHER}")
        articles = admin.count("kb_knowledge", f"short_descriptionSTARTSWITH{ARTICLE}")
    return incidents, problems, changes, articles


def _delete(settings: Any, threads: list[str]) -> None:
    from e2e.change_audit import assert_no_change_field_writes, practice_writers
    from e2e.errors import WorldError
    from e2e.instance import open_client
    from e2e.retire import delete_owned
    from e2e.scenario_records import delete_owned_change

    for thread_id in threads:
        if THREAD.fullmatch(thread_id) is None:
            raise WorldError("refusing to delete a thread that is not this S01 run")
    audit_error: Exception | None = None
    checked = 0
    with open_client(settings, settings.sn_agent_user, settings.sn_agent_password) as reader:
        writers = practice_writers(settings)
        with open_client(settings, settings.sn_admin_user, settings.sn_admin_password) as admin:
            for thread_id in threads:
                changes = admin.get_records(
                    "change_request",
                    query=f"correlation_id={thread_id}",
                    fields=["sys_id"],
                    page_size=10,
                    max_records=10,
                )
                for record in changes:
                    change_id = str(record.get("sys_id") or "")
                    if len(change_id) != 32:
                        continue
                    try:
                        assert_no_change_field_writes(reader, change_id, writers)
                        checked += 1
                    except Exception as exc:
                        audit_error = exc
                    delete_owned_change(admin, change_id)
                incidents = admin.get_records(
                    "incident",
                    query=f"correlation_id={thread_id}",
                    fields=["sys_id"],
                    page_size=10,
                    max_records=10,
                )
                for row in incidents:
                    delete_owned(admin, "incident", [str(row.get("sys_id") or "")])
    print(f"s01 delete requested={len(threads)}")
    if audit_error is not None:
        raise audit_error
    print(f"s01 audit changes={checked} forbidden=none")


if __name__ == "__main__":
    sys.exit(main())
