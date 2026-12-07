"""What each scenario script says will happen. This is not a ServiceNow read.

A full run captures one set of rows per label below, including E07's control
and the injected case. E12's several changes share the problems named here.
The decoy is an expected false positive. The burst is expected to open nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

# scenario, ci, mechanism, should_open, planted, confirms, records that mechanism.
# C11 is planted and should open, and the script leaves the cause unconfirmed.
_DETECTIONS = (
    ("E02", "syn-store-checkout", "log_rotation_stopped", True, True, True, True),
    ("E03", "syn-store-web", "", True, False, False, False),
    ("E04", "syn-stg-lx-001", "worker_not_restarted", True, True, True, True),
    ("E05", "syn-ful-inventory", "connection_pool_exhausted", True, True, True, True),
    ("E06", "syn-pay-gateway", "", False, False, False, False),
    ("E06", "syn-pay-recon", "", True, False, False, False),
    ("E06", "syn-pay-fraud", "cache_not_cleared", True, True, True, True),
    ("E07-control", "syn-prd-lx-073", "log_rotation_stopped", True, True, True, True),
    ("E07", "syn-prd-lx-073", "log_rotation_stopped", True, True, True, True),
    ("E08", "syn-store-checkout", "log_rotation_stopped", True, True, True, True),
    ("E09", "syn-store-checkout", "log_rotation_stopped", True, True, True, True),
    ("E10", "syn-hr-benefits", "log_rotation_stopped", True, True, True, True),
    ("E11", "syn-store-catalog", "worker_not_restarted", True, True, False, False),
    ("E12", "syn-hr-benefits", "log_rotation_stopped", True, True, True, True),
    ("E12", "syn-hr-payroll", "service_account_key_stale", True, True, True, True),
    ("E12", "syn-hr-recruiting", "stale_feature_flag", True, True, True, True),
    ("E12", "syn-ful-inventory", "connection_pool_exhausted", True, True, True, True),
)

# scenario, outcome, hold reason, close. standard is not an authority decision.
_AUTHORITIES = (
    ("E02", "approved", "", "successful"),
    ("E03", "held", "emergency_not_delegated", ""),
    ("E04", "standard", "", "successful"),
    ("E05", "approved", "", "unsuccessful"),
    ("E07-control", "approved", "", ""),
    ("E07", "approved", "", ""),
    ("E08", "approved", "", "successful"),
    ("E09", "held", "criterion_unreadable", ""),
    ("E10", "held", "kill_switch", ""),
    ("E12", "approved", "", ""),
    ("E12", "held", "autonomy_cap", ""),
    ("E12", "approved", "", ""),
    ("E12", "held", "autonomy_cap", ""),
    ("E12", "approved", "", "unsuccessful"),
    ("E12", "held", "breaker_open", ""),
    ("E12", "approved", "", ""),
)

# One open problem per row. The newest hold on that problem is the reason.
_HOLDS = (
    ("E03", "emergency_not_delegated"),
    ("E05", "fix_failed_no_alternative"),
    ("E06", "rca_unconfirmed"),
    ("E09", "criterion_unreadable"),
    ("E10", "kill_switch"),
    ("E11", "rca_unconfirmed"),
    ("E12", "autonomy_cap"),
    ("E12", "autonomy_cap"),
    ("E12", "breaker_open"),
)

# Successful closes, including the standard change. Later incidents are the
# ones the script plants after end_date. None of these scripts plant one.
_FIXES = (
    ("E02", 0),
    ("E04", 0),
    ("E08", 0),
)

FULL_RUN = (
    "E01",
    "E02",
    "E03",
    "E04",
    "E05",
    "E06",
    "E07-control",
    "E07",
    "E08",
    "E09",
    "E10",
    "E11",
    "E12",
)


@dataclass(frozen=True)
class Detection:
    scenario: str
    ci: str
    mechanism: str
    should_open: bool
    planted: bool
    confirms: bool
    records_mechanism: bool


@dataclass(frozen=True)
class Authority:
    scenario: str
    outcome: str
    hold: str
    close: str


def detections(names: set[str]) -> tuple[Detection, ...]:
    return tuple(
        Detection(
            scenario=row[0],
            ci=row[1],
            mechanism=row[2],
            should_open=row[3],
            planted=row[4],
            confirms=row[5],
            records_mechanism=row[6],
        )
        for row in _DETECTIONS
        if row[0] in names
    )


def authorities(names: set[str]) -> tuple[Authority, ...]:
    return tuple(
        Authority(scenario=row[0], outcome=row[1], hold=row[2], close=row[3])
        for row in _AUTHORITIES
        if row[0] in names
    )


def holds(names: set[str]) -> tuple[tuple[str, str], ...]:
    return tuple(row for row in _HOLDS if row[0] in names)


def fixes(names: set[str]) -> tuple[tuple[str, int], ...]:
    return tuple(row for row in _FIXES if row[0] in names)
