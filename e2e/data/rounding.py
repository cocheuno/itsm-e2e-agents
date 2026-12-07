"""Round a metric to four decimal places. Both metric sides import only this."""

from __future__ import annotations


def round_metric(value: float) -> float:
    """Four decimal places. Callers pass a real number, not an empty population."""
    return round(float(value), 4)
