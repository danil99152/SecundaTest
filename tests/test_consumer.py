from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import consumer as consumer_module
from broker_setup import dlq_exchange, payments_exchange
from consumer import process_payment
from models import Payment


@pytest.fixture(autouse=True)
def patch_consumer_deps(db_engine):
    test_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    with (
        patch.object(consumer_module, "async_session_factory", test_factory),
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        yield


@pytest_asyncio.fixture
async def payment(session: AsyncSession):
    p = Payment(
        amount=Decimal("100.00"),
        currency="USD",
        description="test",
        meta={},
        status="pending",
        idempotency_key="consumer-test-idem",
        webhook_url="http://example.com/webhook",
        created_at=datetime.now(timezone.utc),
    )
    session.add(p)
    await session.commit()
    return p


async def _call(payment, attempt=1):
    return {"payment_id": payment.id, "webhook_url": payment.webhook_url, "attempt": attempt}


# ── processing outcome ────────────────────────────────────────────────────────

async def test_successful_payment_sets_status_succeeded(payment, session: AsyncSession):
    with (
        patch("random.random", return_value=0.5),  # < 0.9 → success
        patch("consumer._send_webhook", new_callable=AsyncMock),
    ):
        await process_payment(await _call(payment))

    await session.refresh(payment)
    assert payment.status == "succeeded"
    assert payment.processed_at is not None


async def test_failed_gateway_sets_status_failed(payment, session: AsyncSession):
    with (
        patch("random.random", return_value=0.95),  # >= 0.9 → failure
        patch("consumer._send_webhook", new_callable=AsyncMock),
    ):
        await process_payment(await _call(payment))

    await session.refresh(payment)
    assert payment.status == "failed"


# ── webhook ───────────────────────────────────────────────────────────────────

async def test_sends_webhook_with_correct_payload(payment):
    mock_webhook = AsyncMock()
    with (
        patch("random.random", return_value=0.5),
        patch("consumer._send_webhook", mock_webhook),
    ):
        await process_payment(await _call(payment))

    mock_webhook.assert_called_once()
    url, payload = mock_webhook.call_args[0]
    assert url == payment.webhook_url
    assert payload["payment_id"] == payment.id
    assert payload["status"] == "succeeded"


# ── retry / DLQ ───────────────────────────────────────────────────────────────

async def test_exception_triggers_retry_with_incremented_attempt(payment):
    mock_publish = AsyncMock()
    with (
        patch("random.random", side_effect=RuntimeError("gateway down")),
        patch.object(consumer_module.consumer_broker, "publish", mock_publish),
    ):
        await process_payment(await _call(payment, attempt=1))

    mock_publish.assert_called_once()
    body, kwargs = mock_publish.call_args[0][0], mock_publish.call_args[1]
    assert body["attempt"] == 2
    assert kwargs["exchange"] == payments_exchange


async def test_max_retries_exceeded_sends_to_dlq(payment):
    mock_publish = AsyncMock()
    with (
        patch("random.random", side_effect=RuntimeError("gateway down")),
        patch.object(consumer_module.consumer_broker, "publish", mock_publish),
    ):
        await process_payment(await _call(payment, attempt=3))

    mock_publish.assert_called_once()
    assert mock_publish.call_args[1]["exchange"] == dlq_exchange
    assert mock_publish.call_args[1]["routing_key"] == "payments.dead"
