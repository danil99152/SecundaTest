from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import outbox_poller as poller_module
from models import OutboxEvent
from outbox_poller import _publish_pending

import pytest


@pytest.fixture(autouse=True)
def patch_poller_deps(db_engine):
    test_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    with patch.object(poller_module, "async_session_factory", test_factory):
        yield


@pytest_asyncio.fixture
async def pending_event(session: AsyncSession):
    event = OutboxEvent(
        payment_id="poller-payment-id",
        payload={
            "payment_id": "poller-payment-id",
            "amount": "50.00",
            "currency": "USD",
            "webhook_url": "http://example.com/webhook",
            "attempt": 1,
        },
        published=False,
        created_at=datetime.now(timezone.utc),
    )
    session.add(event)
    await session.commit()
    return event


# ── publish pending ───────────────────────────────────────────────────────────

async def test_publishes_pending_event(pending_event):
    mock_broker = AsyncMock()
    await _publish_pending(mock_broker)
    mock_broker.publish.assert_called_once()


async def test_marks_event_as_published(pending_event, session: AsyncSession):
    mock_broker = AsyncMock()
    await _publish_pending(mock_broker)

    await session.invalidate()
    result = await session.execute(
        select(OutboxEvent).where(OutboxEvent.id == pending_event.id)
    )
    event = result.scalar_one()
    assert event.published is True
    assert event.published_at is not None


async def test_publishes_correct_payload(pending_event):
    mock_broker = AsyncMock()
    await _publish_pending(mock_broker)

    payload = mock_broker.publish.call_args[0][0]
    assert payload["payment_id"] == "poller-payment-id"
    assert payload["amount"] == "50.00"


async def test_skips_already_published_events(session: AsyncSession):
    event = OutboxEvent(
        payment_id="already-published",
        payload={"payment_id": "already-published"},
        published=True,
        created_at=datetime.now(timezone.utc),
    )
    session.add(event)
    await session.commit()

    mock_broker = AsyncMock()
    await _publish_pending(mock_broker)
    mock_broker.publish.assert_not_called()


async def test_publish_failure_leaves_event_unpublished(pending_event, session: AsyncSession):
    mock_broker = AsyncMock()
    mock_broker.publish.side_effect = RuntimeError("broker unavailable")
    await _publish_pending(mock_broker)

    await session.invalidate()
    result = await session.execute(
        select(OutboxEvent).where(OutboxEvent.id == pending_event.id)
    )
    event = result.scalar_one()
    assert event.published is False
