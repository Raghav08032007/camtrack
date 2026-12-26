"""Phase 6: no invented numbers.

Before an answer is shown, every number in it must appear in what the tools returned for this question (or in the
question itself, so "last 7 days" can be echoed). A number found nowhere in them is treated as invented: the
answer is withheld and the miss is written to the audit log. This is a necessary check, not a proof of
correctness: a number can appear in the tool results and still be quoted for the wrong thing. The 50-question
eval checks correctness separately against counts taken straight from the database.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

# Digits in any script the assistant writes (ASCII, Tamil and Devanagari digits are normalised to ASCII first).
_DIGIT_MAP = {ord(c): str(i) for i, c in enumerate("௦௧௨௩௪௫௬௭௮௯")}
_DIGIT_MAP.update({ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")})
_NUMBER = re.compile(r"(?<![\d.])\d+(?:,\d{2,3})*(?:\.\d+)?")  # letters before digits do not hide them
_LINK = re.compile(r"\(/[^)\s]*\)|/[a-z]+\?[^\s)]*")


def _norm(token: str) -> str:
    t = token.replace(",", "")
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    t = t.lstrip("0") or "0"
    return t


def numbers_in(text: str) -> list[str]:
    text = _LINK.sub(" ", (text or "").translate(_DIGIT_MAP))
    return [_norm(m.group(0)) for m in _NUMBER.finditer(text)]


def _walk(value: Any) -> Iterable[str]:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        yield str(value)
        if isinstance(value, float) and 0 < abs(value) < 1:  # a share may be quoted as a percentage
            yield str(round(value * 100, 1))
            yield str(round(value * 100))
        return
    if isinstance(value, str):
        yield value
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "sources":
                continue
            yield from _walk(v)
        return
    if isinstance(value, (list, tuple)):
        for v in value:
            yield from _walk(v)


def allowed_numbers(tool_results: Iterable[Any], question: str = "") -> set[str]:
    pool: set[str] = set(numbers_in(question))
    for result in tool_results:
        for piece in _walk(result):
            pool.update(numbers_in(piece))
    return pool


def unverified_numbers(answer: str, tool_results: Iterable[Any], question: str = "") -> list[str]:
    pool = allowed_numbers(list(tool_results), question)
    return [n for n in numbers_in(answer) if n not in pool]


def dumps(result: Any) -> str:
    return json.dumps(result, ensure_ascii=False, default=str)
