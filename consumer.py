import asyncio
import logging
import random
from datetime import datetime, timezone

import httpx
from faststream import FastStream
from faststream.rabbit import RabbitBroker

from broker_setup import dlq_exchange, dlq_queue, payments_exchange, payments_queue
from config import settings
from database import async_session_factory
from models import Payment
from sqlalchemy import update

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_RETRIES = 3
WEBHOOK_RETRIES = 3

consumer_broker = RabbitBroker(settings.rabbitmq_url)
app = FastStream(consumer_broker)


async def _send_webhook(url: str, payload: dict) -> None:
    async with httpx.AsyncClient() as client:
        for attempt in range(WEBHOOK_RETRIES):
            try:
                resp = await client.post(url, json=payload, timeout=10.0)
                if resp.status_code < 500:
                    return
            except Exception:
                logger.warning("Webhook attempt %d failed for %s", attempt + 1, url)
            if attempt < WEBHOOK_RETRIES - 1:
                await asyncio.sleep(2**attempt)
    logger.error("All webhook attempts exhausted for %s", url)


# Declare DLQ infrastructure first so it exists before payments.new queue is declared
# (payments.new references payments_dlq_exchange in x-dead-letter-exchange argument)
@consumer_broker.subscriber(dlq_queue, dlq_exchange)
async def handle_dlq(body: dict) -> None:
    logger.error("Dead letter received: payment_id=%s attempts=%s", body.get("payment_id"), body.get("attempt"))


@consumer_broker.subscriber(payments_queue, payments_exchange)
async def process_payment(body: dict) -> None:
    payment_id: str = body.get("payment_id", "")
    webhook_url: str = body.get("webhook_url", "")
    attempt: int = int(body.get("attempt", 1))

    logger.info("Processing payment %s (attempt %d)", payment_id, attempt)

    try:
        await asyncio.sleep(random.uniform(2, 5))
        success = random.random() < 0.9
        new_status = "succeeded" if success else "failed"
        now = datetime.now(timezone.utc)

        async with async_session_factory() as session:
            async with session.begin():
                await session.execute(
                    update(Payment)
                    .where(Payment.id == payment_id)
                    .values(status=new_status, processed_at=now)
                )

        logger.info("Payment %s -> %s", payment_id, new_status)

        if webhook_url:
            await _send_webhook(webhook_url, {
                "payment_id": payment_id,
                "status": new_status,
                "processed_at": now.isoformat(),
            })

    except Exception:
        logger.exception("Error processing payment %s (attempt %d)", payment_id, attempt)

        if attempt < MAX_RETRIES:
            await asyncio.sleep(2 ** (attempt - 1))
            await consumer_broker.publish(
                {**body, "attempt": attempt + 1},
                exchange=payments_exchange,
                routing_key="payments.new",
            )
        else:
            await consumer_broker.publish(
                body,
                exchange=dlq_exchange,
                routing_key="payments.dead",
            )


if __name__ == "__main__":
    asyncio.run(app.run())
