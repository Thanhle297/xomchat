"""Fixture dùng chung: CSDL SQLite trong bộ nhớ cho mọi test của backend."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from xomchat.db import create_engine, create_session_factory, init_db


@pytest_asyncio.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    """Engine ``sqlite+aiosqlite:///:memory:`` (StaticPool), đã ``init_db``."""
    eng = create_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Một AsyncSession gắn với ``engine``; tự đóng khi test xong."""
    async with create_session_factory(engine)() as s:
        yield s
