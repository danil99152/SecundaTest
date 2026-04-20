import asyncio
import logging
from datetime import datetime, timezone

from faststream.rabbit import RabbitBroker
from sqlalchemy import select

from broker_setup import payments_exchange
from database import async_session_factory
from models import OutboxEvent

logger = logging.getLogger(__name__)

POLL_INTERVAL = 2  # seconds
BATCH_SIZE = 10


async def _publish_pending(broker: RabbitBroker) -> None:
    async with async_session_factory() as session:
        async with session.begin():
            result = await session.execute(
                select(OutboxEvent)
                .where(OutboxEvent.published == False)  # noqa: E712
                .with_for_update(skip_locked=True)
                .order_by(OutboxEvent.created_at)
                .limit(BATCH_SIZE)
            )
            events = result.scalars().all()

            for event in events:
                try:
                    await broker.publish(
                        event.payload,
                        exchange=payments_exchange,
                        routing_key="payments.new",
                    )
                    event.published = True
                    event.published_at = datetime.now(timezone.utc)
                except Exception:
                    logger.exception("Failed to publish outbox event %s", event.id)
                    # leave published=False to retry next poll


async def outbox_poller_task(broker: RabbitBroker) -> None:
    while True:
        try:
            await _publish_pending(broker)
        except Exception:
            logger.exception("Outbox poller error")
        await asyncio.sleep(POLL_INTERVAL)
