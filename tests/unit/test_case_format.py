"""The viewer samples and an exported case use one format."""

import json
from pathlib import Path

from e2e.reports.case_format import validate_case


def _samples() -> list[Path]:
    root = Path(__file__).resolve().parents[3] / "ChangeManagementAgent" / "viewer" / "cases"
    return [
        root / "E02-sample.json",
        root / "E09-sample.json",
        root / "E11-sample.json",
    ]


def test_the_three_hand_made_samples_match_the_format() -> None:
    for path in _samples():
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert validate_case(payload) == [], path.name
