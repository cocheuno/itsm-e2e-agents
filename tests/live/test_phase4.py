"""Phase 4 gate. Opt in with pytest tests/live/test_phase4.py -m live.

A doctor failure or an outside-update guard failure stops the run. Neither is
retried.
"""

from __future__ import annotations

import logging

import pytest

from e2e.cli import configure_logging
from e2e.doctor import run_doctor
from e2e.errors import WorldError
from e2e.probes import prove_authority_reads
from e2e.scenarios import run_scenarios
from e2e.settings import load_settings

_ORDER = ("E02", "E04", "E06", "E08", "E09", "E11")


@pytest.mark.live
def test_phase4_gate() -> None:
    settings = load_settings()
    configure_logging(settings.secret_values())
    logging.getLogger("cm_agents").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    report = run_doctor(settings)
    print(report.text())
    if not report.ok:
        raise WorldError("doctor failed before the role probe")
    if any(line.startswith("shared instance warn:") for line in report.lines):
        raise WorldError("doctor warned before the role probe")
    roles = prove_authority_reads(settings)
    print(f"authority roles={','.join(roles) if roles else 'none'}")
    for name in _ORDER:
        assert run_scenarios(settings, name) == 0
        assert run_scenarios(settings, name) == 0
    from tests.live import s01_gate

    assert s01_gate.main() == 0
