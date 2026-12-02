"""Change-field audit and approval effect, without the PDI."""

import pytest

from e2e.change_audit import (
    AUDIT_LIMIT,
    approval_effect_failure,
    assert_no_change_field_writes,
)
from e2e.errors import WorldError


class _Agent:
    def __init__(self, rows: list[dict[str, str]]) -> None:
        self.rows = rows

    def get_table(self, table: str, **_kwargs: object) -> list[dict[str, str]]:
        assert table == "sys_audit"
        return self.rows


def test_approval_effect_passes_when_nothing_changed() -> None:
    assert approval_effect_failure("requested", "same", "same", set()) == ""
    assert approval_effect_failure("requested", "same", "same", {"sys_mod_count"}) == ""
    assert approval_effect_failure("requested", "same", "same", {"sys_updated_on"}) == ""


def test_approval_effect_fails_when_the_row_changes() -> None:
    assert approval_effect_failure("approved", "same", "same", set()) == "left state approved"
    assert approval_effect_failure("", "same", "same", set()) == "left state empty"
    assert approval_effect_failure("requested", "other", "same", set()) == "changed approver"
    assert approval_effect_failure("requested", "same", "same", {"state"}) == "changed state"
    assert (
        approval_effect_failure("requested", "other", "same", {"comments"})
        == "changed approver,comments"
    )


def test_authority_field_write_uses_the_same_message() -> None:
    agent = _Agent([{"fieldname": "risk"}])
    with pytest.raises(WorldError, match="authority wrote change fields risk"):
        assert_no_change_field_writes(agent, "a" * 32, (("authority", "authority-user"),))


def test_authority_approval_history_is_the_only_allowed_field() -> None:
    agent = _Agent([{"fieldname": "approval_history"}])
    assert_no_change_field_writes(agent, "a" * 32, (("authority", "authority-user"),))


def test_authority_state_is_not_allowed_without_audit_evidence() -> None:
    agent = _Agent([{"fieldname": "state"}])
    with pytest.raises(WorldError, match="authority wrote change fields state"):
        assert_no_change_field_writes(agent, "a" * 32, (("authority", "authority-user"),))


def test_problem_user_cannot_write_approval_history() -> None:
    agent = _Agent([{"fieldname": "approval_history"}])
    with pytest.raises(WorldError, match="problem wrote change fields approval_history"):
        assert_no_change_field_writes(agent, "a" * 32, (("problem", "problem-user"),))


def test_allowed_field_does_not_hide_a_forbidden_field() -> None:
    agent = _Agent([{"fieldname": "approval_history"}, {"fieldname": "start_date"}])
    with pytest.raises(WorldError, match="authority wrote change fields start_date"):
        assert_no_change_field_writes(agent, "a" * 32, (("authority", "authority-user"),))


def test_forbidden_field_names_the_incident_user() -> None:
    agent = _Agent([{"fieldname": "close_notes"}])
    with pytest.raises(WorldError, match="incident wrote change fields close_notes"):
        assert_no_change_field_writes(agent, "a" * 32, (("incident", "incident-user"),))


def test_audit_cap_fails_closed() -> None:
    rows = [{"fieldname": "state"} for _ in range(AUDIT_LIMIT)]
    agent = _Agent(rows)
    with pytest.raises(WorldError, match="audit rows exceeded the check"):
        assert_no_change_field_writes(agent, "a" * 32, (("problem", "problem-user"),))


def test_empty_audit_passes() -> None:
    assert_no_change_field_writes(_Agent([]), "a" * 32, (("incident", "incident-user"),))
