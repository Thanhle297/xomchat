"""Kiểm thử services.presence: đăng ký hiện diện và phát sự kiện."""

from __future__ import annotations

import pytest
from fakes import Env

from xomchat.errors import BadRequest
from xomchat.schemas import RoomCreateIn
from xomchat.services import conversations, presence


@pytest.fixture
def env(session):
    return Env(session)


async def test_offline_until_connected_and_connection_counting(env):
    an = await env.user("an")
    reg = env.ctx.presence
    assert reg.effective_status(an.id, 99) == "offline"
    assert reg.connect(an.id) is True      # kết nối đầu tiên
    assert reg.connect(an.id) is False     # tab thứ hai
    assert reg.effective_status(an.id, 99) == "online"
    assert reg.disconnect(an.id) is False  # còn một tab
    assert reg.is_connected(an.id)
    assert reg.disconnect(an.id) is True   # kết nối cuối
    assert reg.effective_status(an.id, 99) == "offline"


async def test_invisible_shows_offline_to_others(env):
    an = await env.user("an", online=True)
    reg = env.ctx.presence
    reg.set_status(an.id, "invisible")
    assert reg.effective_status(an.id, 99) == "offline"
    assert reg.own_status(an.id) == "invisible"
    reg.set_status(an.id, "busy")
    assert reg.effective_status(an.id, 99) == "busy"
    with pytest.raises(ValueError):
        reg.set_status(an.id, "offline")


async def test_on_user_connected_notifies_friends_and_room_members(env):
    an, binh, cuong = [await env.user(n) for n in ("an", "binh", "cuong")]
    await env.befriend(an, binh)
    room = await conversations.create_room(
        env.ctx, env.db, cuong, RoomCreateIn(name="Phòng thử")
    )
    await conversations.join_room(env.ctx, env.db, an, room.id)
    env.notifier.clear()
    assert env.ctx.presence.connect(an.id)
    await presence.on_user_connected(env.ctx, env.db, an)
    assert env.notifier.recipients("presence.update") == {binh.id}
    assert env.notifier.frames("presence.update")[0]["data"]["status"] == "online"
    assert env.notifier.recipients("room.presence") == {cuong.id}
    data = env.notifier.frames("room.presence")[0]["data"]
    assert data == {"conv_id": room.id, "username": "an", "joined": True}


async def test_on_user_disconnected_broadcasts_offline_unless_invisible(env):
    an, binh = await env.user("an", online=True), await env.user("binh")
    await env.befriend(an, binh)
    env.ctx.presence.disconnect(an.id)
    await presence.on_user_disconnected(env.ctx, env.db, an)
    frame = env.notifier.frames("presence.update", binh.id)[0]
    assert frame["data"]["status"] == "offline"
    env.notifier.clear()
    env.ctx.presence.connect(an.id)
    env.ctx.presence.set_status(an.id, "invisible")
    env.ctx.presence.disconnect(an.id)
    await presence.on_user_disconnected(env.ctx, env.db, an)
    await presence.on_user_connected(env.ctx, env.db, an)
    assert env.notifier.sent == []  # invisible: không phát gì


async def test_set_presence_invisible_appears_offline_to_friends(env):
    an, binh = await env.user("an", online=True), await env.user("binh")
    await env.befriend(an, binh)
    out = await presence.set_presence(env.ctx, env.db, an, "invisible", "bận chút")
    # chính mình thấy trạng thái thật (MeOut), bạn bè chỉ thấy offline
    assert out.status == "invisible" and out.status_msg == "bận chút"
    data = env.notifier.frames("presence.update", binh.id)[0]["data"]
    assert data == {"username": "an", "status": "offline", "status_msg": "bận chút"}
    with pytest.raises(BadRequest):
        await presence.set_presence(env.ctx, env.db, an, "xyz")
