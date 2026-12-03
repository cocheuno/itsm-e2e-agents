"""A change-graph failure keeps the frame that raised it."""

from __future__ import annotations

from e2e.adapters.change import failure_line


def test_a_name_error_keeps_the_raising_function() -> None:
    def _boom() -> None:
        raise NameError("name 'Any' is not defined")

    try:
        _boom()
    except NameError as exc:
        text = failure_line(exc)
    assert "type=NameError" in text
    assert "Any" in text
    assert "_boom" in text
    assert "test_failure_line.py:" in text
    assert ":\\" not in text
