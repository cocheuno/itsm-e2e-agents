"""Compare live SYN-INC- incidents with the seed-42 fixture.

The anchor is 2026-10-27. Reference fields are not compared: the fixture
stores a CI name and the instance stores a sys_id.
"""

from __future__ import annotations

from collections import Counter

from cm_agents.data.generate import generate, parse_anchor
from cm_agents.data.load import values_match
from cm_agents.servicenow.client import ServiceNowClient

SEED = 42
ANCHOR = "2026-10-27"
FIELDS = (
    "state",
    "active",
    "impact",
    "urgency",
    "priority",
    "opened_at",
    "resolved_at",
    "closed_at",
    "close_code",
)


def change_seed_field_report(
    client: ServiceNowClient,
) -> tuple[int, int, int, Counter[str]]:
    """Return matched rows, fixture rows, matching New rows, and mismatch counts."""
    fixtures = generate(SEED, parse_anchor(ANCHOR))
    expected = {
        str(row["key"]): row
        for row in fixtures["incidents"]
        if str(row.get("key") or "").startswith("SYN-INC-")
    }
    rows = client.get_records(
        "incident",
        query="correlation_idSTARTSWITHSYN-INC-",
        fields=["correlation_id", *FIELDS],
        page_size=200,
        max_records=500,
    )
    bad: Counter[str] = Counter()
    matched = 0
    new_ok = 0
    seen: set[str] = set()
    for row in rows:
        key = str(row.get("correlation_id") or "")
        seen.add(key)
        want = expected.get(key)
        if want is None:
            bad["extra"] += 1
            continue
        ok = True
        for field in FIELDS:
            if field == "active":
                same = values_match(want.get("active"), row.get("active"))
            else:
                same = _text(want.get(field)) == _text(row.get(field))
            if not same:
                bad[field] += 1
                ok = False
        if ok:
            matched += 1
            if str(want.get("state") or "") == "1":
                new_ok += 1
    absent = len(set(expected) - seen)
    if absent:
        bad["absent"] = absent
    return matched, len(expected), new_ok, bad


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()[:19]
