import logging
import os
import signal
import time

from app.db import SessionLocal
from app.services.webhooks import deliver_due_webhooks
from app.services.agents import mark_stale_agents_offline

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("agent_gateway.worker")
_running = True


def _stop(signum, frame) -> None:
    global _running
    _running = False


def main() -> None:
    global _running
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    poll_seconds = max(1, int(os.getenv("WEBHOOK_WORKER_POLL_SECONDS", "2")))
    logger.info("Webhook delivery worker started")
    while _running:
        try:
            with SessionLocal() as db:
                offline_count = mark_stale_agents_offline(db)
                delivered = deliver_due_webhooks(db, limit=20)
            if offline_count:
                logger.info("Marked %s stale Agents offline", offline_count)
            if delivered:
                logger.info("Delivered %s webhook events", delivered)
        except Exception:
            logger.exception("Webhook delivery worker iteration failed")
        time.sleep(poll_seconds)
    logger.info("Webhook delivery worker stopped")


if __name__ == "__main__":
    main()
