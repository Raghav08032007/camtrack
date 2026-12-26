"""Indian number plates: tidy a read, check its format, and compare two plates allowing for common misreads.

No OCR here. A plate reader (an OCR model) is a separate, optional component; this module only handles the
text it returns, the text a guard types in a register, and the owner's vehicle lists. Pure Python, no Flask.

Formats checked (Motor Vehicles Act registration marks):
  * standard  SS DD L{0,3} NNNN  e.g. TN 09 AB 1234, DL 3C AB 1234 (Delhi: district digit + category letter)
  * BH series YY BH NNNN L{1,2}  e.g. 22 BH 1234 AA
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

# State and union-territory codes in use, plus older codes still seen on plates (OR, UA, DN, TS).
STATE_CODES = {
    "AN", "AP", "AR", "AS", "BR", "CG", "CH", "DD", "DL", "DN", "GA", "GJ", "HP", "HR", "JH", "JK", "KA",
    "KL", "LA", "LD", "MH", "ML", "MN", "MP", "MZ", "NL", "OD", "OR", "PB", "PY", "RJ", "SK", "TN", "TR",
    "TS", "TG", "UK", "UA", "UP", "WB",
}

# Characters OCR models and people mix up. In a letter slot a digit becomes its look-alike letter and vice versa.
TO_LETTER = {"0": "O", "1": "I", "2": "Z", "4": "A", "5": "S", "6": "G", "7": "T", "8": "B"}
TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "G": "6", "B": "8", "T": "7"}
CONFUSABLE = {frozenset(p) for p in [("0", "O"), ("0", "Q"), ("0", "D"), ("1", "I"), ("1", "L"), ("2", "Z"),
                                      ("5", "S"), ("6", "G"), ("8", "B"), ("7", "T"), ("4", "A"), ("M", "N"),
                                      ("U", "V"), ("C", "G"), ("E", "F"), ("P", "R"), ("K", "X")]}
CONFUSION_COST = 0.25

STANDARD = re.compile(r"^([A-Z]{2})(\d{1,2})([A-Z]{0,3})(\d{1,4})$")
BH = re.compile(r"^(\d{2})(BH)(\d{4})([A-Z]{1,2})$")


def normalise(text: Any) -> str:
    """Upper case, letters and digits only. 'tn-09 ab 1234' -> 'TN09AB1234'."""
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def check_format(text: Any) -> dict[str, Any]:
    """Is this a well-formed Indian plate? Returns kind (standard | bh_series | unknown), state and display form."""
    plate = normalise(text)
    m = STANDARD.match(plate)
    if m and m.group(1) in STATE_CODES and int(m.group(2)) > 0:
        state, district, letters, number = m.groups()
        if state == "DL" and len(district) == 1 and letters:  # Delhi: DL 3C AB 1234 (district digit + category)
            district, letters = district + letters[0], letters[1:]
        shown = " ".join(p for p in (state, district, letters, number) if p)
        return {"plate": plate, "valid": True, "kind": "standard", "state": state, "display": shown}
    m = BH.match(plate)
    if m:
        year, _, number, letters = m.groups()
        return {"plate": plate, "valid": True, "kind": "bh_series", "state": None,
                "display": f"{year} BH {number} {letters}"}
    return {"plate": plate, "valid": False, "kind": "unknown", "state": None, "display": plate}


def _fit(chars: str, slots: str) -> Optional[tuple[str, int]]:
    """Force each char into its slot type (L letter / D digit) using look-alikes. Returns (text, substitutions)."""
    out, subs = [], 0
    for ch, slot in zip(chars, slots):
        if slot == "L":
            if ch.isalpha():
                out.append(ch)
            elif ch in TO_LETTER:
                out.append(TO_LETTER[ch])
                subs += 1
            else:
                return None
        else:
            if ch.isdigit():
                out.append(ch)
            elif ch in TO_DIGIT:
                out.append(TO_DIGIT[ch])
                subs += 1
            else:
                return None
    return "".join(out), subs


def repair(text: Any, max_subs: int = 2) -> dict[str, Any]:
    """Fix look-alike characters only when exactly one well-formed plate is the cheapest fix.

    'TN O9 AB 1Z34' -> 'TN09AB1234' (2 fixes). A read that fits two different plates equally well is left as it is
    (ambiguous), so a repair never invents a plate. Returns check_format() plus repaired, substitutions, ambiguous.
    """
    plate = normalise(text)
    direct = check_format(plate)
    if direct["valid"]:
        return {**direct, "repaired": False, "substitutions": 0, "ambiguous": False}
    n = len(plate)
    options: dict[str, int] = {}
    # standard: 2 state letters, 1-2 district digits, 0-3 letters, 1-4 digits (prefer 4)
    for d in (1, 2):
        for letters in range(0, 4):
            num = n - 2 - d - letters
            if not 1 <= num <= 4:
                continue
            fitted = _fit(plate, "LL" + "D" * d + "L" * letters + "D" * num)
            if fitted and fitted[0][:2] in STATE_CODES and check_format(fitted[0])["valid"]:
                options[fitted[0]] = min(options.get(fitted[0], 99), fitted[1])
    for letters in (1, 2):
        if n == 8 + letters:
            fitted = _fit(plate, "DDLLDDDD" + "L" * letters)
            if fitted and fitted[0][2:4] == "BH":
                options[fitted[0]] = min(options.get(fitted[0], 99), fitted[1])
    if not options:
        return {**direct, "repaired": False, "substitutions": 0, "ambiguous": False}
    best = min(options.values())
    winners = [p for p, c in options.items() if c == best]
    if best > max_subs or len(winners) != 1:
        return {**direct, "repaired": False, "substitutions": 0, "ambiguous": len(winners) > 1}
    return {**check_format(winners[0]), "repaired": True, "substitutions": best, "ambiguous": False}


def plate_distance(a: Any, b: Any) -> float:
    """Edit distance where swapping look-alikes (0/O, 8/B, 1/I ...) costs 0.25 and anything else costs 1."""
    s, t = normalise(a), normalise(b)
    if s == t:
        return 0.0
    prev = [float(j) for j in range(len(t) + 1)]
    for i, cs in enumerate(s, 1):
        cur = [float(i)] + [0.0] * len(t)
        for j, ct in enumerate(t, 1):
            if cs == ct:
                sub = 0.0
            elif frozenset((cs, ct)) in CONFUSABLE:
                sub = CONFUSION_COST
            else:
                sub = 1.0
            cur[j] = min(prev[j] + 1.0, cur[j - 1] + 1.0, prev[j - 1] + sub)
        prev = cur
    return round(prev[-1], 3)


def best_match(read: Any, candidates: Iterable[tuple[Any, Any]], max_cost: float = 1.0) -> Optional[dict[str, Any]]:
    """Closest candidate plate to a read, or None. candidates: (key, plate_text) pairs.

    A match must be within max_cost and strictly closer than the runner-up, so two similar plates on a list never
    get confused with each other.
    """
    scored = sorted(((plate_distance(read, plate), key, plate) for key, plate in candidates if normalise(plate)),
                    key=lambda x: x[0])
    if not scored or scored[0][0] > max_cost:
        return None
    if len(scored) > 1 and scored[1][0] <= scored[0][0]:
        return None
    cost, key, plate = scored[0]
    return {"key": key, "plate": normalise(plate), "cost": cost, "exact": cost == 0.0}


# -- accuracy of a plate reader against labelled crops ----------------------------------------------------------
def char_errors(read: Any, truth: Any) -> int:
    """Plain Levenshtein distance (every mistake counts 1): used for the character error rate."""
    s, t = normalise(read), normalise(truth)
    prev = list(range(len(t) + 1))
    for i, cs in enumerate(s, 1):
        cur = [i] + [0] * len(t)
        for j, ct in enumerate(t, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (cs != ct))
        prev = cur
    return prev[-1]


def score_reads(pairs: Iterable[tuple[Any, Any]]) -> dict[str, Any]:
    """pairs: (read or None, truth). Exact-plate accuracy, character error rate, and how many were not read."""
    rows = [(None if r is None else normalise(r), normalise(t)) for r, t in pairs if normalise(t)]
    n = len(rows)
    if n == 0:
        return {"plates": 0, "exact": 0, "exact_pct": None, "not_read": 0, "cer_pct": None}
    exact = sum(1 for r, t in rows if r == t)
    not_read = sum(1 for r, _ in rows if not r)
    chars = sum(len(t) for _, t in rows)
    errors = sum(char_errors(r or "", t) for r, t in rows)
    return {"plates": n, "exact": exact, "exact_pct": round(100.0 * exact / n, 1), "not_read": not_read,
            "cer_pct": round(100.0 * errors / chars, 1) if chars else None}
