"""Kiểm thử services.messages: gửi, lịch sử, đã đọc, BUZZ, đang gõ, rate limit."""

from __future__ import annotations

import pytest
from fakes import Env

from xomchat.config import Settings
from xomchat.errors import BadRequest, Forbidden, RateLimited
from xomchat.schemas import GroupCreateIn
from xomchat.services import conversations, messages


@pytest.fixture
def env(session):
    return Env(session)


async def dm_pair(env):
    """Hai bạn an, binh và hội thoại dm của họ; sự kiện đã được xoá."""
    an, binh = await env.user("an"), await env.user("binh")
    await env.befriend(an, binh)
    dm = await conversations.open_dm(env.ctx, env.db, an, "binh")
    env.notifier.clear()
    return an, binh, dm


async def test_send_message_notifies_every_member_including_sender(env):
    an, binh, dm = await dm_pair(env)
    out = await messages.send_message(env.ctx, env.db, an, dm.id, "xin chào", "c-1")
    assert out.sender == "an" and out.kind == "text" and out.client_msg_id == "c-1"
    assert env.notifier.recipients("msg.new") == {an.id, binh.id}
    sent = env.notifier.frames("msg.new")[0]["data"]["message"]
    assert sent["id"] == out.id and sent["text"] == "xin chào"
    assert sent["created_at"].endswith("Z")


async def test_outsider_cannot_send_or_read(env):
    an, binh, dm = await dm_pair(env)
    cuong = await env.user("cuong")
    with pytest.raises(Forbidden):
        await messages.send_message(env.ctx, env.db, cuong, dm.id, "chen ngang")
    with pytest.raises(Forbidden):
        await messages.history(env.ctx, env.db, cuong, dm.id)
    with pytest.raises(Forbidden):
        await messages.typing(env.ctx, env.db, cuong, dm.id, True)
    assert env.notifier.sent == []


async def test_blank_or_too_long_text_is_bad_request(env):
    an, binh, dm = await dm_pair(env)
    for bad in ("", "   \n", "x" * 2001):
        with pytest.raises(BadRequest):
            await messages.send_message(env.ctx, env.db, an, dm.id, bad)


async def test_text_keeps_indentation(env):
    an, binh, dm = await dm_pair(env)
    code = "  def f():\n    pass"
    out = await messages.send_message(env.ctx, env.db, an, dm.id, code)
    assert out.text == code


async def test_rate_limit_burst_then_refill(env):
    an, binh, dm = await dm_pair(env)
    for i in range(10):  # burst mặc định 10
        await messages.send_message(env.ctx, env.db, an, dm.id, f"m{i}")
    with pytest.raises(RateLimited):
        await messages.send_message(env.ctx, env.db, an, dm.id, "quá nhanh")
    # người khác không bị ảnh hưởng
    await messages.send_message(env.ctx, env.db, binh, dm.id, "tôi vẫn gửi được")
    env.clock.advance(1.0)  # nạp lại 5 token
    await messages.send_message(env.ctx, env.db, an, dm.id, "ổn rồi")


async def test_rate_limit_uses_settings(env):
    small = Env(env.db, Settings(msg_rate=1.0, msg_burst=2))
    an, binh = await small.user("an"), await small.user("binh")
    await small.befriend(an, binh)
    dm = await conversations.open_dm(small.ctx, small.db, an, "binh")
    await messages.send_message(small.ctx, small.db, an, dm.id, "1")
    await messages.send_message(small.ctx, small.db, an, dm.id, "2")
    with pytest.raises(RateLimited):
        await messages.send_message(small.ctx, small.db, an, dm.id, "3")


async def test_history_paginates_with_before_id_ascending(env):
    an, binh, dm = await dm_pair(env)
    ids = []
    for i in range(7):
        env.clock.advance(1)  # tránh chạm rate limit
        sent = await messages.send_message(env.ctx, env.db, an, dm.id, f"m{i}")
        ids.append(sent.id)
    page1 = await messages.history(env.ctx, env.db, binh, dm.id, limit=3)
    assert [m.id for m in page1] == ids[4:]
    page2 = await messages.history(
        env.ctx, env.db, binh, dm.id, before_id=page1[0].id, limit=3
    )
    assert [m.id for m in page2] == ids[1:4]
    page3 = await messages.history(env.ctx, env.db, binh, dm.id, before_id=page2[0].id)
    assert [m.id for m in page3] == ids[:1]
    assert len(await messages.history(env.ctx, env.db, binh, dm.id, limit=9999)) == 7


async def test_unread_counts_follow_last_read_id_and_never_decrease(env):
    an, binh, dm = await dm_pair(env)
    sent = [await messages.send_message(env.ctx, env.db, an, dm.id, f"m{i}")
            for i in range(3)]

    async def unread_of(user):
        return (await conversations.list_conversations(env.ctx, env.db, user))[0].unread

    assert await unread_of(binh) == 3 and await unread_of(an) == 0
    await messages.mark_read(env.ctx, env.db, binh, dm.id, sent[1].id)
    assert await unread_of(binh) == 1
    await messages.mark_read(env.ctx, env.db, binh, dm.id, sent[0].id)  # lùi: bỏ qua
    assert await unread_of(binh) == 1
    await messages.mark_read(env.ctx, env.db, binh, dm.id, 10**6)  # vượt: chặn lại
    assert await unread_of(binh) == 0
    later = await messages.send_message(env.ctx, env.db, an, dm.id, "mới")
    assert await unread_of(binh) == 1 and later.id > sent[-1].id


async def test_buzz_stores_message_notifies_and_respects_cooldown(env):
    an, binh, dm = await dm_pair(env)
    out = await messages.buzz(env.ctx, env.db, an, dm.id)
    assert out.kind == "buzz" and out.sender == "an"
    assert env.notifier.recipients("buzz") == {binh.id}
    assert env.notifier.frames("buzz")[0]["data"] == {"conv_id": dm.id, "from": "an"}
    assert env.notifier.recipients("msg.new") == {an.id, binh.id}
    with pytest.raises(RateLimited):
        await messages.buzz(env.ctx, env.db, an, dm.id)
    env.clock.advance(9.9)
    with pytest.raises(RateLimited):
        await messages.buzz(env.ctx, env.db, an, dm.id)
    env.clock.advance(0.2)  # đủ 10 giây
    await messages.buzz(env.ctx, env.db, an, dm.id)
    history = await messages.history(env.ctx, env.db, an, dm.id)
    assert [m.kind for m in history] == ["buzz", "buzz"]


async def test_buzz_in_group_is_bad_request_and_keeps_cooldown(env):
    an, binh, dm = await dm_pair(env)
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh"])
    )
    with pytest.raises(BadRequest):
        await messages.buzz(env.ctx, env.db, an, group.id)
    await messages.buzz(env.ctx, env.db, an, dm.id)  # chưa bị tính cooldown


async def test_typing_goes_to_others_and_is_not_stored(env):
    an, binh, dm = await dm_pair(env)
    await messages.typing(env.ctx, env.db, an, dm.id, True)
    assert env.notifier.recipients("typing") == {binh.id}
    assert env.notifier.frames("typing")[0]["data"] == {
        "conv_id": dm.id, "username": "an", "is_typing": True
    }
    assert await messages.history(env.ctx, env.db, an, dm.id) == []


async def test_sender_is_marked_as_read_up_to_own_message(env):
    an, binh, dm = await dm_pair(env)
    await messages.send_message(env.ctx, env.db, binh, dm.id, "1")
    await messages.send_message(env.ctx, env.db, an, dm.id, "2")
    listed = await conversations.list_conversations(env.ctx, env.db, an)
    assert listed[0].unread == 0  # trả lời nghĩa là đã đọc tin "1"
