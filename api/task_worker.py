"""Run queued JobHunter background tasks outside the API process.

Usage:
    python -m api.task_worker
"""
from __future__ import annotations

import argparse
import logging

from db.database import init_db
from api.tasks import work_forever, work_once

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run JobHunter AI queued background tasks.")
    parser.add_argument("--once", action="store_true", help="Process at most one queued task and exit.")
    parser.add_argument("--worker-id", default=None, help="Stable worker ID for task audit records.")
    parser.add_argument("--poll-seconds", type=float, default=2.0, help="Idle polling interval.")
    args = parser.parse_args()

    init_db()
    if args.once:
        task = work_once(args.worker_id)
        if task:
            logging.info("Task %s finished with status %s", task["id"], task["status"])
        else:
            logging.info("No queued task found.")
        return
    work_forever(args.worker_id, poll_seconds=args.poll_seconds)


if __name__ == "__main__":
    main()
