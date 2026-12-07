"""Bookable counselling slots (COUNSELLING_SPEC §2, §3.2). Pure: no I/O.

A counsellor's weekly blocks are in Bangladesh time, which has no daylight saving, so a block
on a given weekday is the same wall-clock span every week. Slots are cut from the start of each
block at the session length; a tail shorter than a session is not offered. Everything going in
and coming out is timezone-aware, and what comes out is UTC, which is how bookings are stored
and compared.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from itertools import pairwise

from app.core.dates import BD_TZ

# Offered from 2 hours ahead to 14 days ahead (§3.2).
LEAD = timedelta(hours=2)
HORIZON = timedelta(days=14)


@dataclass(frozen=True)
class Block:
    weekday: int  # Monday 0 … Sunday 6, as date.weekday()
    start: time
    end: time


Interval = tuple[datetime, datetime]


def overlaps(a: Interval, b: Interval) -> bool:
    """Half-open: a session ending at 18:00 does not clash with one starting at 18:00."""
    return a[0] < b[1] and b[0] < a[1]


def block_problems(blocks: Sequence[Block]) -> list[str]:
    """Why a weekly schedule can't be saved, as error codes. Empty when it can."""
    problems: list[str] = []
    for block in blocks:
        if not 0 <= block.weekday <= 6:
            problems.append("weekday")
        if block.end <= block.start:
            problems.append("block_order")
    for day in range(7):
        same_day = sorted((b for b in blocks if b.weekday == day), key=lambda b: b.start)
        if any(a.end > b.start for a, b in pairwise(same_day)):
            problems.append("block_overlap")
    return sorted(set(problems))


def free_slots(
    blocks: Iterable[Block],
    *,
    session_minutes: int,
    now: datetime,
    time_off: Iterable[Interval] = (),
    busy: Iterable[Interval] = (),
    lead: timedelta = LEAD,
    horizon: timedelta = HORIZON,
) -> list[datetime]:
    """Start times (UTC) a parent may book, earliest first.

    `time_off` and `busy` (already booked sessions) remove any slot they overlap, so a session
    booked under an older session length still blocks every new slot it touches.
    """
    length = timedelta(minutes=session_minutes)
    earliest, latest = now + lead, now + horizon
    blocked = [*time_off, *busy]
    by_day: dict[int, list[Block]] = {}
    for block in blocks:
        by_day.setdefault(block.weekday, []).append(block)

    found: set[datetime] = set()
    day = earliest.astimezone(BD_TZ).date()
    last = latest.astimezone(BD_TZ).date()
    while day <= last:
        for block in by_day.get(day.weekday(), []):
            start = datetime.combine(day, block.start, BD_TZ)
            end = datetime.combine(day, block.end, BD_TZ)
            slot = start
            while slot + length <= end:
                if earliest <= slot <= latest and not any(
                    overlaps((slot, slot + length), other) for other in blocked
                ):
                    found.add(slot.astimezone(UTC))
                slot += length
        day += timedelta(days=1)
    return sorted(found)
