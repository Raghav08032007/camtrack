"""Spreadsheet-safe CSV cells (Phase 12).

Camera names, labels and notes are typed by people. A cell that starts with = + - @ (or a tab or carriage return)
is run as a formula by Excel, LibreOffice and Google Sheets when the owner opens the export, so such a cell is
prefixed with an apostrophe, which the spreadsheet shows as plain text. Numbers stay numbers.
"""

from __future__ import annotations

from typing import Any, Iterable

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def cell(value: Any) -> Any:
    if value is None or isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text = str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def row(values: Iterable[Any]) -> list[Any]:
    return [cell(v) for v in values]
