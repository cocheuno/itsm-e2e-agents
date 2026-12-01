"""The outside-update guard names each incident and does not print a sys_id."""

from e2e.guard import outside_update_message


def test_outside_update_message_names_each_incident() -> None:
    text = outside_update_message(
        [
            {
                "number": "INC0012345",
                "correlation_id": "SYN-E2E-20261120-0256",
                "sys_updated_by": "syn.svc.e2e_change",
            },
            {
                "number": "INC0099999",
                "correlation_id": "",
                "sys_updated_by": "system",
            },
        ]
    )
    assert text == (
        "incidents updated outside this run=2\n"
        "number=INC0012345 correlation=SYN-E2E-20261120-0256 "
        "updated_by=syn.svc.e2e_change\n"
        "number=INC0099999 correlation=empty updated_by=system"
    )
    assert "sys_id" not in text
