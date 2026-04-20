from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import OutboxEvent

VALID_HEADERS = {"X-API-Key": "secret-api-key", "Idempotency-Key": "idem-001"}
VALID_BODY = {
    "amount": "99.99",
    "currency": "USD",
    "description": "Test payment",
    "webhook_url": "http://example.com/webhook",
}


# ── create payment ────────────────────────────────────────────────────────────

async def test_create_payment_returns_202(client):
    r = await client.post("/api/v1/payments", json=VALID_BODY, headers=VALID_HEADERS)
    # breakpoint()
    assert r.status_code == 202
    data = r.json()
    assert data["status"] == "pending"
    assert "payment_id" in data
    assert "created_at" in data


async def test_create_payment_idempotency(client):
    r1 = await client.post("/api/v1/payments", json=VALID_BODY, headers=VALID_HEADERS)
    r2 = await client.post("/api/v1/payments", json=VALID_BODY, headers=VALID_HEADERS)
    assert r1.status_code == r2.status_code == 202
    assert r1.json()["payment_id"] == r2.json()["payment_id"]


async def test_outbox_event_created_atomically(client, session: AsyncSession):
    r = await client.post("/api/v1/payments", json=VALID_BODY, headers=VALID_HEADERS)
    payment_id = r.json()["payment_id"]

    # expire identity map so we actually hit the DB
    await session.invalidate()

    result = await session.execute(
        select(OutboxEvent).where(OutboxEvent.payment_id == payment_id)
    )
    event = result.scalar_one_or_none()
    assert event is not None
    assert event.published is False
    assert event.payload["payment_id"] == payment_id
    assert event.payload["amount"] == "99.99"


# ── get payment ───────────────────────────────────────────────────────────────

async def test_get_payment_returns_200(client):
    r = await client.post("/api/v1/payments", json=VALID_BODY, headers=VALID_HEADERS)
    payment_id = r.json()["payment_id"]

    r2 = await client.get(
        f"/api/v1/payments/{payment_id}",
        headers={"X-API-Key": "secret-api-key"},
    )
    assert r2.status_code == 200
    data = r2.json()
    assert data["id"] == payment_id
    assert data["status"] == "pending"
    assert data["currency"] == "USD"
    assert data["processed_at"] is None


async def test_get_payment_not_found(client):
    r = await client.get(
        "/api/v1/payments/nonexistent-id",
        headers={"X-API-Key": "secret-api-key"},
    )
    assert r.status_code == 404


# ── auth ──────────────────────────────────────────────────────────────────────

async def test_missing_api_key_returns_422(client):
    r = await client.post(
        "/api/v1/payments",
        json=VALID_BODY,
        headers={"Idempotency-Key": "idem-001"},
    )
    assert r.status_code == 422


async def test_invalid_api_key_returns_401(client):
    r = await client.post(
        "/api/v1/payments",
        json=VALID_BODY,
        headers={"X-API-Key": "wrong-key", "Idempotency-Key": "idem-001"},
    )
    assert r.status_code == 401


async def test_missing_idempotency_key_returns_422(client):
    r = await client.post(
        "/api/v1/payments",
        json=VALID_BODY,
        headers={"X-API-Key": "secret-api-key"},
    )
    assert r.status_code == 422


# ── validation ────────────────────────────────────────────────────────────────

async def test_invalid_currency_returns_422(client):
    body = {**VALID_BODY, "currency": "GBP"}
    r = await client.post("/api/v1/payments", json=body, headers=VALID_HEADERS)
    assert r.status_code == 422
