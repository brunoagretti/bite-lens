"""Run with `uv run python -m bitelens.worker`."""

import logging
import signal
from threading import Event

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from bitelens.db import get_engine
from bitelens.settings import get_settings
from bitelens.worker.service import Worker, configured_judge

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    stop = Event()

    def shutdown(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    worker = Worker(sessionmaker(get_engine()), configured_judge(get_settings()))
    while not stop.is_set():
        try:
            if not worker.run_once():
                stop.wait(1)
        except OperationalError as exc:
            logger.warning("Worker database operation failed (%s)", type(exc).__name__)
            stop.wait(2)


if __name__ == "__main__":
    main()
