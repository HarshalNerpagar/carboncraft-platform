"""
CarbonCraft AI System - Dedicated Scheduler Runner

Runs the APScheduler instance in a dedicated process, separate from
the Gunicorn workers. This ensures:

1. Only ONE scheduler runs (no duplicate job execution)
2. Scheduler survives worker restarts
3. No race conditions from multiple schedulers in different workers

Run with: python -m app.scheduler_runner

This should be run in a separate container with replicas=1.
"""

import asyncio
import logging
import signal
import sys

# Configure logging before imports
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

from app.core.log_redaction import install as _install_log_redaction  # noqa: E402
_install_log_redaction()


async def main():
    """
    Main entry point for the dedicated scheduler process.

    Starts the scheduler and keeps the process alive until shutdown signal.
    """
    from app.services.scheduler import start_scheduler, stop_scheduler

    logger.info("Starting dedicated scheduler process...")

    # Start the scheduler
    start_scheduler()

    # Set up shutdown handling
    shutdown_event = asyncio.Event()

    def shutdown_handler(signum, frame):
        logger.info(f"Received signal {signum}, initiating shutdown...")
        shutdown_event.set()

    signal.signal(signal.SIGTERM, shutdown_handler)
    signal.signal(signal.SIGINT, shutdown_handler)

    logger.info("Scheduler running. Waiting for shutdown signal...")

    try:
        # Wait for shutdown signal
        await shutdown_event.wait()
    except asyncio.CancelledError:
        pass
    finally:
        logger.info("Shutting down scheduler...")
        stop_scheduler()
        logger.info("Scheduler stopped")


if __name__ == "__main__":
    asyncio.run(main())
