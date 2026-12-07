"""The change being decided does not count against its own autonomy caps."""

from cm_agents.data.import_time import parse_utc

from e2e.authority.limits import rebuild, within_caps
from e2e.evidence import DecisionWorld

_CI = "a" * 32
_USER = "b" * 32
_SUBJECT = "c" * 32
_OTHER = "d" * 32
_AUTHORITY = "syn.svc.change_authority"
_NOW = parse_utc("2026-11-08 04:00:00")


class _Client:
    def __init__(self, changes: list[dict[str, str]]) -> None:
        self._changes = changes

    def get_records(self, table: str, **_kwargs: object) -> list[dict[str, str]]:
        if table == "incident":
            return []
        if table == "change_request":
            return self._changes
        raise AssertionError(table)

    def get_table(self, table: str, **_kwargs: object) -> list[dict[str, str]]:
        if table == "sys_user":
            return [{"sys_id": _USER, "user_name": _AUTHORITY}]
        if table == "sysapproval_approver":
            return [
                {"sysapproval": row["sys_id"], "approver": _USER, "sys_updated_by": _AUTHORITY}
                for row in self._changes
            ]
        if table == "sys_journal_field":
            return []
        raise AssertionError(table)


def _change(sys_id: str, correlation: str, *, state: str = "-3") -> dict[str, str]:
    return {
        "sys_id": sys_id,
        "correlation_id": correlation,
        "cmdb_ci": _CI,
        "state": state,
        "type": "normal",
        "close_code": "",
        "closed_at": "",
        "start_date": "2026-11-08 03:00:00",
    }


def _world() -> DecisionWorld:
    return DecisionWorld(
        ci_index={
            "syn-store-checkout": {
                "ci_class": "cmdb_ci_appl",
                "service": "SYN Online Store",
                "schedule": "SYN Tier-1 Maintenance (Sat 22:00-Sun 04:00)",
            }
        },
        id_to_name={_CI: "syn-store-checkout"},
    )


def _caps(changes: list[dict[str, str]], subject: str) -> str:
    ledger = rebuild(
        _Client(changes),
        _world(),
        ci_name="syn-store-checkout",
        service="SYN Online Store",
        now=_NOW,
        authority_user=_AUTHORITY,
        subject_id=subject,
    )
    return within_caps(ledger, risk="4")


def test_the_open_change_does_not_block_its_own_authorize() -> None:
    changes = [_change(_SUBJECT, "SYN-E2E-E2E-aaaaaaaa-CHG-1")]
    assert _caps(changes, _SUBJECT) == "pass"


def test_another_open_change_on_the_ci_blocks() -> None:
    changes = [
        _change(_SUBJECT, "SYN-E2E-E2E-aaaaaaaa-CHG-1"),
        _change(_OTHER, "SYN-E2E-E2E-bbbbbbbb-CHG-1"),
    ]
    assert _caps(changes, _SUBJECT) == "fail"


def test_two_other_approvals_in_the_week_block() -> None:
    def closed(sys_id: str, correlation: str, closed_at: str) -> dict[str, str]:
        row = _change(sys_id, correlation, state="3")
        row["close_code"] = "successful"
        row["closed_at"] = closed_at
        return row

    changes = [
        _change(_SUBJECT, "SYN-E2E-E2E-aaaaaaaa-CHG-1"),
        closed("e" * 32, "SYN-E2E-E2E-cccccccc-CHG-1", "2026-11-07 04:00:00"),
        closed("f" * 32, "SYN-E2E-E2E-dddddddd-CHG-1", "2026-11-06 04:00:00"),
    ]
    assert _caps(changes, _SUBJECT) == "fail"


def test_an_unsuccessful_close_names_the_change_and_the_window() -> None:
    row = _change("e" * 32, "SYN-E2E-E2E-eeeeeeee-CHG-1", state="3")
    row["close_code"] = "unsuccessful"
    row["closed_at"] = "2026-11-08 04:00:00"
    row["number"] = "CHG0009"
    row["start_date"] = ""
    ledger = rebuild(
        _Client([row]),
        _world(),
        ci_name="syn-store-checkout",
        service="SYN Online Store",
        now=_NOW,
        authority_user=_AUTHORITY,
        subject_id=_SUBJECT,
    )
    assert ledger.breaker_open
    assert ledger.breaker_evidence == (
        "CHG0009 closed unsuccessful. The window ends 2026-11-22 04:00:00.",
    )
