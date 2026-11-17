"""Periodic task reminder polling, managed by FastAPI lifespan."""
import asyncio
import logging

from app.services.task_reminder_service import dispatch_due_task_reminders

logger = logging.getLogger(__name__)
POLL_INTERVAL_SECONDS = 30


async def reminder_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(dispatch_due_task_reminders)
        except Exception as exc:
            # Avoid exception text/URLs in case an HTTP client includes secrets.
            logger.error("Task reminder poll failed (%s)", type(exc).__name__)
        await asyncio.sleep(POLL_INTERVAL_SECONDS)
