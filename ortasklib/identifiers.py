"""Generate and insert ortask heading identifiers (docs/identifiers.md).

``tb-`` identifiers name a task that had none, from a b1060time timestamp of
the moment ortask first edits it. ``tc-`` identifiers replace a clashing
identifier during explicit conflict repair. Both add five random base60 digits
when the plainer form is already taken, so a redraw never needs the clock.

The clock and the random source are module attributes so tests can pin them.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Callable, Iterable

from orglib.syntax import BASE60_DIGITS, HEADING_RE, canonical_id

RANDOM_DIGITS = 5
RANDOM_SPACE = 60 ** RANDOM_DIGITS
MAX_DRAWS = 100
TC_REPAIR_PASSES = 4

now_utc: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
randbelow: Callable[[int], int] = secrets.randbelow


class IdentifierError(RuntimeError):
    """Raised when no unused identifier could be drawn."""


def base60(value: int, width: int) -> str:
    """Encode ``value`` in the b1060 alphabet, zero-padded to ``width``."""
    if value < 0 or value >= 60 ** width:
        raise ValueError(f"{value} does not fit in {width} base60 digits")
    digits = []
    for _ in range(width):
        value, digit = divmod(value, 60)
        digits.append(BASE60_DIGITS[digit])
    return "".join(reversed(digits))


def b1060_timestamp(moment: datetime) -> str:
    """``YYYYMMDD-hms`` in UTC, one base60 digit each for hour, minute, second."""
    utc = moment.astimezone(timezone.utc)
    return (
        f"{utc:%Y%m%d}-{BASE60_DIGITS[utc.hour]}"
        f"{BASE60_DIGITS[utc.minute]}{BASE60_DIGITS[utc.second]}"
    )


def _random_part() -> str:
    return base60(randbelow(RANDOM_SPACE), RANDOM_DIGITS)


def _taken(existing: Iterable[str | None]) -> set[str]:
    return {canonical_id(value) for value in existing if value}


def new_tb_id(existing: Iterable[str | None]) -> str:
    """A ``tb-`` identifier not in ``existing``.

    The plain second-resolution form when it is free; otherwise the same
    timestamp plus a random suffix, drawn again until unused.
    """
    taken = _taken(existing)
    plain = f"tb-{b1060_timestamp(now_utc())}"
    if plain not in taken:
        return plain
    for _ in range(MAX_DRAWS):
        candidate = f"{plain}-{_random_part()}"
        if candidate not in taken:
            return candidate
    raise IdentifierError("could not draw an unused tb- identifier")


def new_tc_id(old_id: str, existing: Iterable[str | None]) -> str:
    """A ``tc-`` identifier for a task whose identifier ``old_id`` clashes.

    ``tc-`` + five random base60 digits + ``old_id`` without its leading ``t``.
    """
    if not old_id.startswith("t"):
        raise ValueError(f"not an ortask identifier: {old_id}")
    taken = _taken(existing)
    for _ in range(MAX_DRAWS):
        candidate = f"tc-{_random_part()}-{old_id[1:]}"
        if candidate not in taken:
            return candidate
    raise IdentifierError(f"could not draw an unused tc- identifier for {old_id}")


def insert_heading_id(line: str, task_id: str) -> str:
    """Insert ``task_id`` into a task heading that has no identifier.

    It goes right after the state keyword and optional priority cookie, the
    only place the parser reads one. Everything else on the line is kept.
    """
    match = HEADING_RE.match(line)
    if match is None or match.group("id") is not None:
        raise ValueError("heading cannot take an identifier safely")
    at = match.start("text")
    before, after = line[:at], line[at:]
    if before and not before[-1].isspace():
        before += " "
    if after.strip():
        updated = f"{before}{task_id} {after}"
    else:
        updated = f"{before}{task_id}{after}"
    check = HEADING_RE.match(updated)
    if check is None or check.group("id") != task_id:
        raise ValueError("heading cannot take an identifier safely")
    return updated


def replace_heading_id(line: str, old_id: str, new_id: str) -> str:
    """Swap one heading's identifier token, keeping the rest of the line."""
    match = HEADING_RE.match(line)
    if match is None or match.group("id") != old_id:
        raise ValueError("heading identifier changed; re-run repair")
    start, end = match.span("id")
    updated = line[:start] + new_id + line[end:]
    check = HEADING_RE.match(updated)
    if check is None or check.group("id") != new_id:
        raise ValueError("replacement identifier does not parse")
    return updated
