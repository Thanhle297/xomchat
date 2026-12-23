"""Kiểm thử lược đồ CSDL, init_db và các ràng buộc."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from xomchat.db import DEFAULT_ROOMS, create_engine, init_db
from xomchat.models import AuthSession, Conversation, Member, Message, User


def make_user(username: str) -> User:
    return User(username=username, display_name=username.title(),
                pw_hash="h", salt="s")


async def test_init_db_creates_six_default_rooms(session):
    rooms = (
        await session.scalars(select(Conversation).where(Conversation.kind == "room"))
    ).all()
    assert len(rooms) == 6
    assert {(r.name, r.category) for r in rooms} == {
        (n, c) for n, _t, c in DEFAULT_ROOMS
    }
    assert "Quán cà phê Hà Nội" in {r.name for r in rooms}


async def test_init_db_is_idempotent(engine, session):
    await init_db(engine)
    await init_db(engine)
    total = await session.scalar(select(func.count()).select_from(Conversation))
    assert total == 6


async def test_username_must_be_unique(session):
    session.add(make_user("an"))
    await session.commit()
    session.add(make_user("an"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_dm_key_must_be_unique(session):
    session.add(Conversation(kind="dm", dm_key="1:2"))
    await session.commit()
    session.add(Conversation(kind="dm", dm_key="1:2"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_multiple_null_dm_keys_allowed(session):
    session.add_all([Conversation(kind="group", name="a"),
                     Conversation(kind="group", name="b")])
    await session.commit()  # NULL không vi phạm UNIQUE


async def test_foreign_keys_are_enforced(session):
    session.add(Member(conv_id=999, user_id=999))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_foreign_keys_pragma_on(session):
    value = await session.scalar(text("PRAGMA foreign_keys"))
    assert value == 1


async def test_invalid_kind_rejected_by_check_constraint(session):
    session.add(Conversation(kind="channel"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_timestamps_round_trip_as_utc_aware(session):
    user = make_user("an")
    session.add(user)
    await session.commit()
    session.expire_all()
    loaded = await session.scalar(select(User).where(User.username == "an"))
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at.utcoffset() == timedelta(0)
    assert abs(datetime.now(timezone.utc) - loaded.created_at) < timedelta(minutes=1)


async def test_message_ids_increase_and_are_not_reused(session):
    conv = Conversation(kind="group", name="g")
    session.add(conv)
    await session.flush()
    first = Message(conv_id=conv.id, text="1")
    session.add(first)
    await session.commit()
    await session.delete(first)
    await session.commit()
    second = Message(conv_id=conv.id, text="2")
    session.add(second)
    await session.commit()
    assert second.id > first.id


async def test_session_token_is_primary_key(session):
    user = make_user("an")
    session.add(user)
    await session.flush()
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    session.add(AuthSession(token="t", user_id=user.id, expires_at=expires))
    await session.commit()
    session.add(AuthSession(token="t", user_id=user.id, expires_at=expires))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_file_db_uses_wal_journal_mode(tmp_path):
    eng = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'wal.db'}")
    try:
        await init_db(eng)
        async with eng.connect() as conn:
            mode = (await conn.execute(text("PRAGMA journal_mode"))).scalar()
        assert mode == "wal"
    finally:
        await eng.dispose()


async def test_messages_has_index_on_conv_id_and_id(session):
    rows = (await session.execute(text("PRAGMA index_list('messages')"))).all()
    found = False
    for row in rows:
        cols = (
            await session.execute(text(f"PRAGMA index_info('{row[1]}')"))
        ).all()
        if [c[2] for c in cols] == ["conv_id", "id"]:
            found = True
    assert found
