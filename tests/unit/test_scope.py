"""Decisions on the shared PDI ignore the other project's marker."""

from e2e.scope import decision_correlation_allowed, select_decision_rows


def test_decision_rows_keep_seed_and_this_build_only() -> None:
    rows = [
        {"key": "SYN-CHG-0001"},
        {"key": "SYN-OPEN-01"},
        {"key": "SYN-REL-app-1"},
        {"correlation_id": "SYN-INC-0001"},
        {"correlation_id": "E2E-INC-C02-001"},
        {"correlation_id": "E2E-PRB-841def279ed25e56"},
        {"correlation_id": "SYN-E2E-E2E-ab12cd34-CHG-2"},
        {"correlation_id": "SYN-E2E-20261120-0256"},
        {"correlation_id": "SYN-E2E-20261120-0256-P01"},
        {"correlation_id": ""},
        {"key": ""},
    ]
    kept = [row.get("correlation_id") or row.get("key") for row in select_decision_rows(rows)]
    assert kept == [
        "SYN-CHG-0001",
        "SYN-OPEN-01",
        "SYN-REL-app-1",
        "SYN-INC-0001",
        "E2E-INC-C02-001",
        "E2E-PRB-841def279ed25e56",
        "SYN-E2E-E2E-ab12cd34-CHG-2",
    ]
    assert not decision_correlation_allowed("SYN-E2E-20261120-0256-P01")
    assert not decision_correlation_allowed("")
