"""Fictional brand catalogue and serial-number check rules.

Standard library only, so it can also be used as a small CLI by data scripts:

    python backend/app/domain/brands.py check NW-2114-00387-1
    python backend/app/domain/brands.py make noordwind 21 14 387
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

BRANDS_PATH = Path(__file__).resolve().parents[3] / "data" / "brands.json"
LETTERS23 = "ABCDEFGHJKLMNPRSTUVWXYZ"


@dataclass(frozen=True)
class SerialCheck:
    brand_id: str | None
    valid: bool
    reason: str


def mod11_check(digits: str) -> str:
    total = sum(int(d) * w for d, w in zip(digits, range(10, 1, -1), strict=True))
    c = (11 - total % 11) % 11
    return "X" if c == 10 else str(c)


def letter23_check(digits: str) -> str:
    total = sum(int(d) * (i + 1) for i, d in enumerate(digits))
    return LETTERS23[total % 23]


def luhn_check(digits: str) -> str:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d)
        if i % 2 == 0:  # rightmost digit is doubled (check digit gets appended after)
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return str((10 - total % 10) % 10)


@cache
def load_brands(path: str | None = None) -> dict[str, Any]:
    p = Path(path) if path else BRANDS_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def brand_by_id(brand_id: str) -> dict[str, Any] | None:
    return next((b for b in load_brands()["brands"] if b["id"] == brand_id), None)


def check_serial(serial: str) -> SerialCheck:
    s = serial.strip().upper()
    for brand in load_brands()["brands"]:
        m = re.match(brand["serial"]["regex"], s)
        if not m:
            continue
        rule = brand["serial"]["check_rule"]
        if rule == "mod11":
            digits = m.group(1) + m.group(2) + m.group(3)
            week = int(m.group(2))
            if not 1 <= week <= 53:
                return SerialCheck(brand["id"], False, "week out of range")
            expected = mod11_check(digits)
            given = m.group(4)
        elif rule == "weighted_letter23":
            digits = m.group(2) + m.group(3)
            expected = letter23_check(digits)
            given = m.group(4)
        elif rule == "luhn":
            digits = m.group(1) + m.group(2)
            expected = luhn_check(digits)
            given = m.group(3)
        else:  # pragma: no cover - data error
            return SerialCheck(brand["id"], False, f"unknown rule {rule}")
        if given != expected:
            return SerialCheck(brand["id"], False, "check character mismatch")
        return SerialCheck(brand["id"], True, "ok")
    return SerialCheck(None, False, "no brand format matches")


def make_serial(brand_id: str, *parts: str | int) -> str:
    """Build a valid serial. noordwind: yy, ww, seq; ardenne_thermique: plant, yy, seq; polderlucht: yyyy, seq."""
    if brand_id == "noordwind":
        yy, ww, seq = (int(p) for p in parts)
        digits = f"{yy:02d}{ww:02d}{seq:05d}"
        return f"NW-{yy:02d}{ww:02d}-{seq:05d}-{mod11_check(digits)}"
    if brand_id == "ardenne_thermique":
        plant, yy, seq = str(parts[0]).upper(), int(parts[1]), int(parts[2])
        digits = f"{yy:02d}{seq:06d}"
        return f"AT-{plant}-{digits}-{letter23_check(digits)}"
    if brand_id == "polderlucht":
        yyyy, seq = int(parts[0]), int(parts[1])
        digits = f"{yyyy:04d}{seq:06d}"
        return f"PL-{yyyy:04d}-{seq:06d}-{luhn_check(digits)}"
    raise ValueError(f"unknown brand {brand_id}")


def find_error_code(code: str, brand_id: str | None = None) -> tuple[str, dict[str, Any]] | None:
    c = code.strip().upper()
    for brand in load_brands()["brands"]:
        if brand_id and brand["id"] != brand_id:
            continue
        for ec in brand["error_codes"]:
            if ec["code"] == c:
                return brand["id"], ec
    return None


if __name__ == "__main__":  # pragma: no cover
    cmd, *args = sys.argv[1:]
    if cmd == "check":
        for a in args:
            print(a, check_serial(a))
    elif cmd == "make":
        print(make_serial(args[0], *args[1:]))
