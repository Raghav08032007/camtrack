"""Sequence-number ranges shared by the edge agent's event ledger and the server's delivery report."""

from __future__ import annotations

import re
from typing import Any, Iterable

LEDGER_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_RANGES = 5000  # a heartbeat never needs more; more means the report is malformed


def compress_ranges(numbers: Iterable[int]) -> list[list[int]]:
    """[1,2,3,7,9,10] -> [[1,3],[7,7],[9,10]] (heartbeat-sized form of a set of sequence numbers)."""
    out: list[list[int]] = []
    for n in sorted(set(int(x) for x in numbers)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def expand_ranges(ranges: Iterable[Iterable[int]], limit: int = 2_000_000) -> set[int]:
    out: set[int] = set()
    for pair in ranges or []:
        lo, hi = (int(v) for v in pair)
        if lo < 1 or hi < lo or len(out) + (hi - lo + 1) > limit:
            raise ValueError("bad or oversized sequence range")
        out.update(range(lo, hi + 1))
    return out


def clean_ranges(value: Any) -> list[list[int]]:
    """Validate ranges from a heartbeat: a list of [lo, hi] positive integer pairs."""
    if not isinstance(value, list) or len(value) > MAX_RANGES:
        raise ValueError("ranges must be a list of at most %d pairs" % MAX_RANGES)
    out = []
    for pair in value:
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                or not all(isinstance(v, int) and not isinstance(v, bool) for v in pair)
                or pair[0] < 1 or pair[1] < pair[0]):
            raise ValueError("each range must be [lo, hi] with 1 <= lo <= hi")
        out.append([int(pair[0]), int(pair[1])])
    return out
