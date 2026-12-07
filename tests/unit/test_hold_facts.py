"""Hold notes carry the facts, and the held report prints that note."""

from e2e.case_graph import fix_failed_facts
from e2e.reports.held import _latest_hold


def test_a_failed_fix_names_the_change_and_the_catalog_entry() -> None:
    text = fix_failed_facts("CHG0033133", "Fix log rotation on syn-store-checkout")
    assert text == (
        "Change CHG0033133 failed. Catalog entry Fix log rotation on syn-store-checkout."
    )
    assert fix_failed_facts("  ", "") == (
        "Change not recorded failed. Catalog entry not recorded."
    )


def test_the_held_report_keeps_the_facts_on_the_note() -> None:
    note = (
        "Hold breaker_open. CHG9 closed unsuccessful. "
        "The window ends 2026-12-21 01:30:58."
    )
    chosen = _latest_hold([{"value": note, "sys_created_on": "2026-12-07 01:30:58"}])
    assert chosen is not None
    reason, evidence, moment = chosen
    assert reason == "breaker_open"
    assert "CHG9" in evidence
    assert "window ends" in evidence
    assert moment == "2026-12-07 01:30:58"
