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


MAX_ID = 2**31 - 1


class BadInput(Exception):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


def int_arg(field: str, default: Any = None, lo: int | None = None, hi: int | None = None, args=None) -> Any:
    """A whole-number query argument (Phase 12): absent gives `default`, text or a huge number gives HTTP 400
    instead of a crash, and a number outside [lo, hi] is brought inside it."""
    from flask import request

    raw = (args if args is not None else request.args).get(field)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = int(str(raw).strip())
    except ValueError:
        raise BadInput(field, f"'{field}' must be a whole number") from None
    if abs(value) > MAX_ID:
        raise BadInput(field, f"'{field}' is out of range")
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def id_arg(field: str, args=None) -> Any:
    """An optional record id from the query string: None when absent, 400 when not a positive id."""
    value = int_arg(field, args=args)
    if value is not None and value < 1:
        raise BadInput(field, f"'{field}' must be a record id")
    return value


def parse_id(raw: Any) -> int:
    """int() for a record id that also refuses numbers the database cannot hold (raises ValueError)."""
    value = int(str(raw).strip())
    if not 1 <= value <= MAX_ID:
        raise ValueError("not a record id")
    return value
