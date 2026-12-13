"""Entry point: `python -m worker` runs the worker; `python -m worker cleanup` queues an upload cleanup.

The API also queues this cleanup once a day by itself (app/main.py), so no scheduler is needed.
"""

import logging
import sys

from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.services.ai import get_provider
from app.services.jobs import enqueue, publish_pending
from app.services.queues import get_queue_client
from app.services.storage import get_storage
from worker.runner import Worker


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    if argv[1:2] == ["cleanup"]:
        with get_sessionmaker()() as db:
            enqueue(db, "cleanup_uploads")
            db.commit()
        publish_pending(get_sessionmaker(), get_queue_client())
        return 0
    Worker(get_sessionmaker(), get_queue_client(), get_storage(), get_provider(settings), settings).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
