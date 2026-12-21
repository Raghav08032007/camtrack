"""Required-input helper: measured or owner-supplied facts are never filled with invented defaults."""

from typing import Any


class MissingInput(Exception):
    def __init__(self, field: str):
        super().__init__(field)
        self.field = field


_MISSING = object()


def need(payload: dict, field: str, cast=None) -> Any:
    """Return payload[field] (optionally cast); raise MissingInput (HTTP 400) when absent or invalid."""
    value = payload.get(field, _MISSING) if isinstance(payload, dict) else _MISSING
    if value is _MISSING or value is None or value == "":
        raise MissingInput(field)
    if cast is None:
        return value
    try:
        return cast(value)
    except (TypeError, ValueError) as exc:
        raise MissingInput(field) from exc


def optional_float(payload: dict, field: str):
    """Owner-supplied money/value inputs: return float or None. Never a made-up default."""
    value = payload.get(field) if isinstance(payload, dict) else None
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
