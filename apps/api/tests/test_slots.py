"""Counselling slot generation (COUNSELLING_SPEC §2, §3.2; app/core/slots.py). Pure."""

from datetime import UTC, datetime, time, timedelta

from app.core.dates import BD_TZ
from app.core.slots import Block, block_problems, free_slots

# A Monday, 09:00 in Dhaka (03:00 UTC).
MONDAY_9AM = datetime(2026, 12, 7, 9, 0, tzinfo=BD_TZ)


def bd(day: int, hour: int, minute: int = 0) -> datetime:
    """December 2026, Dhaka time, as the UTC value slots come back in."""
    return datetime(2026, 12, day, hour, minute, tzinfo=BD_TZ).astimezone(UTC)


def evening(weekday: int = 0) -> Block:
    return Block(weekday, time(18, 0), time(19, 0))


def test_a_block_is_cut_into_sessions_in_dhaka_time_and_returned_in_utc() -> None:
    slots = free_slots([evening()], session_minutes=20, now=MONDAY_9AM, horizon=timedelta(days=1))
    assert slots == [bd(7, 18), bd(7, 18, 20), bd(7, 18, 40)]
    assert all(s.tzinfo is UTC for s in slots)
    # 18:00 in Dhaka is noon UTC: no daylight saving, so this holds all year.
    assert slots[0].hour == 12


def test_a_tail_shorter_than_a_session_is_not_offered() -> None:
    slots = free_slots([evening()], session_minutes=45, now=MONDAY_9AM, horizon=timedelta(days=1))
    assert slots == [bd(7, 18)]


def test_only_from_two_hours_ahead() -> None:
    now = datetime(2026, 12, 7, 16, 10, tzinfo=BD_TZ)
    slots = free_slots([evening()], session_minutes=20, now=now, horizon=timedelta(days=1))
    # 18:00 is only 1 h 50 min away; 18:20 is 2 h 10 min.
    assert slots == [bd(7, 18, 20), bd(7, 18, 40)]


def test_exactly_two_hours_ahead_is_offered() -> None:
    now = datetime(2026, 12, 7, 16, 0, tzinfo=BD_TZ)
    slots = free_slots([evening()], session_minutes=20, now=now, horizon=timedelta(days=1))
    assert slots[0] == bd(7, 18)


def test_up_to_fourteen_days_ahead_and_no_further() -> None:
    every_monday = free_slots([evening()], session_minutes=60, now=MONDAY_9AM)
    assert every_monday == [bd(7, 18), bd(14, 18)]
    # The Monday 14 days on starts at 18:00, past now + 14 d (09:00): not offered.
    assert bd(21, 18) not in every_monday


def test_time_off_spanning_midnight_removes_both_evenings() -> None:
    late = [Block(0, time(22, 0), time(23, 0)), Block(1, time(0, 0), time(1, 0))]
    away = (datetime(2026, 12, 7, 22, 30, tzinfo=BD_TZ), datetime(2026, 12, 8, 0, 30, tzinfo=BD_TZ))
    slots = free_slots(
        late, session_minutes=30, now=MONDAY_9AM, horizon=timedelta(days=1), time_off=[away]
    )
    # 22:00 ends at 22:30, which is when the time off starts (half-open); 00:30 is after it.
    assert slots == [bd(7, 22), bd(8, 0, 30)]


def test_a_booked_session_blocks_every_slot_it_overlaps() -> None:
    """A session booked under an older, longer length still blocks the new shorter slots."""
    booked = (bd(7, 18), bd(7, 18, 45))
    slots = free_slots(
        [evening()], session_minutes=20, now=MONDAY_9AM, horizon=timedelta(days=1), busy=[booked]
    )
    assert slots == []
    shorter = (bd(7, 18), bd(7, 18, 20))
    slots = free_slots(
        [evening()], session_minutes=20, now=MONDAY_9AM, horizon=timedelta(days=1), busy=[shorter]
    )
    assert slots == [bd(7, 18, 20), bd(7, 18, 40)]


def test_a_block_on_another_weekday_is_not_offered_today() -> None:
    tuesday = Block(1, time(18, 0), time(19, 0))
    slots = free_slots([tuesday], session_minutes=20, now=MONDAY_9AM, horizon=timedelta(days=2))
    assert slots == [bd(8, 18), bd(8, 18, 20), bd(8, 18, 40)]


def test_no_blocks_no_slots() -> None:
    assert free_slots([], session_minutes=20, now=MONDAY_9AM) == []


def test_schedule_problems() -> None:
    assert block_problems([evening(), Block(2, time(9, 0), time(12, 0))]) == []
    assert block_problems([Block(0, time(19, 0), time(18, 0))]) == ["block_order"]
    assert block_problems([Block(7, time(9, 0), time(10, 0))]) == ["weekday"]
    overlapping = [Block(0, time(9, 0), time(11, 0)), Block(0, time(10, 0), time(12, 0))]
    assert block_problems(overlapping) == ["block_overlap"]
    # Back to back is fine.
    touching = [Block(0, time(9, 0), time(10, 0)), Block(0, time(10, 0), time(11, 0))]
    assert block_problems(touching) == []
