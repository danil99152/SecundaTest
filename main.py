import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException
from faststream.rabbit import RabbitBroker
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session
from models import OutboxEvent, Payment
from outbox_poller import outbox_poller_task
from schemas import CreatePaymentRequest, CreatePaymentResponse, PaymentDetailResponse

logging.basicConfig(level=logging.INFO)

rabbit_broker = RabbitBroker(settings.rabbitmq_url)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await rabbit_broker.connect()
    poller = asyncio.create_task(outbox_poller_task(rabbit_broker))
    yield
    poller.cancel()
    try:
        await poller
    except asyncio.CancelledError:
        pass
    await rabbit_broker.close()


app = FastAPI(title="Payment Processing Service", lifespan=lifespan)


def _verify_api_key(x_api_key: str = Header(...)) -> None:
    if x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="Invalid API key")


@app.post("/api/v1/payments", status_code=202, response_model=CreatePaymentResponse)
async def create_payment(
    body: CreatePaymentRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    _: None = Depends(_verify_api_key),
    session: AsyncSession = Depends(get_session),
) -> CreatePaymentResponse:
    result = await session.execute(
        select(Payment).where(Payment.idempotency_key == idempotency_key)
    )
    existing = result.scalar_one_or_none()
    if existing:
        return CreatePaymentResponse(
            payment_id=existing.id,
            status=existing.status,
            created_at=existing.created_at,
        )

    now = datetime.now(timezone.utc)
    payment = Payment(
        amount=body.amount,
        currency=body.currency,
        description=body.description,
        meta=body.metadata,
        status="pending",
        idempotency_key=idempotency_key,
        webhook_url=body.webhook_url,
        created_at=now,
    )
    session.add(payment)
    await session.flush()  # generate payment.id before referencing it in outbox

    outbox_event = OutboxEvent(
        payment_id=payment.id,
        payload={
            "payment_id": payment.id,
            "amount": str(body.amount),
            "currency": body.currency,
            "webhook_url": body.webhook_url,
            "attempt": 1,
        },
        published=False,
        created_at=now,
    )
    session.add(outbox_event)
    await session.commit()

    return CreatePaymentResponse(
        payment_id=payment.id,
        status=payment.status,
        created_at=payment.created_at,
    )


@app.get("/api/v1/payments/{payment_id}", response_model=PaymentDetailResponse)
async def get_payment(
    payment_id: str,
    _: None = Depends(_verify_api_key),
    session: AsyncSession = Depends(get_session),
) -> PaymentDetailResponse:
    result = await session.execute(select(Payment).where(Payment.id == payment_id))
    payment = result.scalar_one_or_none()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    return PaymentDetailResponse.from_orm(payment)
