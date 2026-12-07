"""Counselling housekeeping (COUNSELLING_SPEC §4.4, §3.2, §7.4).

    python -m app.jobs.settle_sessions

Every 5 minutes from cron on the Droplet (deploy/droplet/setup.sh): releases lapsed payment
holds, sends the 1-hour and 15-minute reminders, and decides the outcome of every call whose
join window has closed. Safe to run at any time and as often as you like.
"""

import logging

from app.core.call_outcomes import housekeeping
from app.core.db import SessionLocal


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as db:
        counts = housekeeping(db)
    print(", ".join(f"{name} {count}" for name, count in counts.items()))


if __name__ == "__main__":
    main()
