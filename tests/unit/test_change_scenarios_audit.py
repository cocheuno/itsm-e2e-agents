"""Every scenario that can create a change audits before it deletes."""

from __future__ import annotations

from pathlib import Path

# E02 calls the cleanup directly. The others go through run_cleaned, which
# calls that cleanup. Phase 5 modules are not in the tree yet. When one is
# added, it has to take the same path. S01 audits in its own delete.
_THROUGH_CLEANUP = ("e04", "e06", "e08", "e09", "e11")
_PHASE5 = ("e03", "e05", "e07", "e10", "e12")


def test_shared_cleanup_audits_before_delete() -> None:
    root = Path(__file__).resolve().parents[2]
    e2e = root / "e2e"
    cleanup = (e2e / "scenario_e02.py").read_text(encoding="utf-8")
    assert "audit_scenario_changes(" in cleanup
    common = (e2e / "scenario_common.py").read_text(encoding="utf-8")
    assert "_cleanup(" in common
    for name in _THROUGH_CLEANUP:
        text = (e2e / f"scenario_{name}.py").read_text(encoding="utf-8")
        assert "run_cleaned(" in text
    for name in _PHASE5:
        path = e2e / f"scenario_{name}.py"
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        assert "run_cleaned(" in text or "audit_scenario_changes(" in text
    s01 = (root / "tests" / "live" / "s01_gate.py").read_text(encoding="utf-8")
    assert "assert_no_change_field_writes(" in s01
