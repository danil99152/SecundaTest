from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel

from models import Payment


class CreatePaymentRequest(BaseModel):
    amount: Decimal
    currency: Literal["RUB", "USD", "EUR"]
    description: str
    metadata: dict[str, Any] = {}
    webhook_url: str


class CreatePaymentResponse(BaseModel):
    payment_id: str
    status: str
    created_at: datetime


class PaymentDetailResponse(BaseModel):
    id: str
    amount: Decimal
    currency: str
    description: str
    metadata: dict[str, Any]
    status: str
    idempotency_key: str
    webhook_url: str
    created_at: datetime
    processed_at: datetime | None

    @classmethod
    def from_orm(cls, p: Payment) -> "PaymentDetailResponse":
        return cls(
            id=p.id,
            amount=p.amount,
            currency=p.currency,
            description=p.description,
            metadata=p.meta,
            status=p.status,
            idempotency_key=p.idempotency_key,
            webhook_url=p.webhook_url,
            created_at=p.created_at,
            processed_at=p.processed_at,
        )
