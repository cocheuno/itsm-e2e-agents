"""Pinned sibling commits."""

import json
from pathlib import Path

import pytest

from e2e.pins import PinsError, load_pins, pin_mismatches


def test_live_checkouts_match_pins() -> None:
    assert pin_mismatches() == []


def test_missing_sibling_name(tmp_path: Path) -> None:
    config = tmp_path / "config"
    config.mkdir()
    (config / "pins.json").write_text(
        '{"ChangeManagementAgent": "abc"}\n',
        encoding="utf-8",
    )
    with pytest.raises(PinsError, match="itscm-451z-agent"):
        load_pins(tmp_path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(PinsError, match="config/pins.json"):
        load_pins(tmp_path)


def test_checkout_difference_is_a_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pinned = "b" * 40
    checkout = "d" * 40
    same = "a" * 40
    other = "c" * 40
    config = tmp_path / "config"
    config.mkdir()
    (config / "pins.json").write_text(
        json.dumps(
            {
                "ChangeManagementAgent": same,
                "itscm-451z-agent": pinned,
                "pm-agent-e2e": other,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "e2e.pins.sibling_heads",
        lambda root=None: {
            "ChangeManagementAgent": same,
            "itscm-451z-agent": checkout,
            "pm-agent-e2e": other,
        },
    )
    assert pin_mismatches(tmp_path) == [
        f"itscm-451z-agent pinned {pinned} checkout {checkout}"
    ]
