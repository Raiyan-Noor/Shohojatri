"""Deletes activity videos that may no longer be kept (SCREENING_SPEC §4.10).

    python -m app.jobs.purge_clips

Nightly from cron on the Droplet (deploy/droplet/setup.sh). Safe to run at any time and as often
as you like.
"""

import logging

from app.core.clips import purge
from app.core.db import SessionLocal


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as db:
        deleted = purge(db)
    print(f"purged {deleted} clip(s)")


if __name__ == "__main__":
    main()
