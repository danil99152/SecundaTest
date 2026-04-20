import os
from unittest.mock import AsyncMock, patch

import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import main as app_module
from database import get_session
from models import Base

TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/payments",
)


@pytest_asyncio.fixture
async def db_engine():
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())
    await engine.dispose()


@pytest_asyncio.fixture
async def session(db_engine):
    async with AsyncSession(db_engine, expire_on_commit=False) as s:
        yield s


@pytest_asyncio.fixture
async def client(session):
    async def override_get_session():
        yield session

    async def mock_poller(*_):
        pass

    app_module.app.dependency_overrides[get_session] = override_get_session

    with (
        patch.object(app_module.rabbit_broker, "connect", new_callable=AsyncMock),
        patch.object(app_module.rabbit_broker, "close", new_callable=AsyncMock),
        patch("main.outbox_poller_task", side_effect=mock_poller),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app_module.app), base_url="http://test"
        ) as ac:
            yield ac

    app_module.app.dependency_overrides.clear()
