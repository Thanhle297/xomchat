"""Kiểm thử services.conversations: dm, nhóm, phòng, danh sách hội thoại."""

from __future__ import annotations

import pytest
from fakes import Env
from sqlalchemy import func, select

from xomchat.db import create_engine, create_session_factory, init_db
from xomchat.errors import BadRequest, Conflict, Forbidden, NotFound
from xomchat.models import Conversation, Member, Message
from xomchat.schemas import GroupCreateIn, RoomCreateIn
from xomchat.services import conversations, messages


@pytest.fixture
def env(session):
    return Env(session)


async def three_friends(env):
    """an là bạn của binh và cuong."""
    an, binh, cuong = [await env.user(n) for n in ("an", "binh", "cuong")]
    await env.befriend(an, binh)
    await env.befriend(an, cuong)
    return an, binh, cuong


# --- dm ---------------------------------------------------------------------


async def test_dm_only_with_friends(env):
    an, binh = await env.user("an"), await env.user("binh")
    with pytest.raises(Forbidden):
        await conversations.open_dm(env.ctx, env.db, an, "binh")
    with pytest.raises(BadRequest):
        await conversations.open_dm(env.ctx, env.db, an, "an")
    with pytest.raises(NotFound):
        await conversations.open_dm(env.ctx, env.db, an, "ghost")
    assert binh.id


async def test_dm_open_twice_returns_same_conversation_named_after_other(env):
    an, binh = await env.user("an"), await env.user("binh")
    await env.befriend(an, binh)
    first = await conversations.open_dm(env.ctx, env.db, an, "binh")
    again = await conversations.open_dm(env.ctx, env.db, an, "binh")
    from_other = await conversations.open_dm(env.ctx, env.db, binh, "an")
    assert first.id == again.id == from_other.id
    assert first.kind == "dm" and first.name == "Binh"
    assert from_other.name == "An"
    assert sorted(first.members) == ["an", "binh"]


async def test_new_dm_notifies_other_member_only_once(env):
    an, binh = await env.user("an"), await env.user("binh")
    await env.befriend(an, binh)
    await conversations.open_dm(env.ctx, env.db, an, "binh")
    await conversations.open_dm(env.ctx, env.db, an, "binh")
    assert env.notifier.recipients("conv.update") == {binh.id}
    assert len(env.notifier.frames("conv.update")) == 1


# --- nhóm -------------------------------------------------------------------


async def test_create_group_requires_friends_and_notifies_members(env):
    an, binh, cuong = await three_friends(env)
    dung = await env.user("dung")
    with pytest.raises(Forbidden):
        await conversations.create_group(
            env.ctx, env.db, an, GroupCreateIn(name="x", members=["dung"])
        )
    out = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="Nhóm học", members=["binh", "cuong"])
    )
    assert out.kind == "group" and set(out.members) == {"an", "binh", "cuong"}
    assert out.last_message.kind == "system"
    assert out.last_message.text == "An đã tạo nhóm"
    assert env.notifier.recipients("conv.update") == {an.id, binh.id, cuong.id}
    assert dung.id not in env.notifier.recipients("conv.update")


async def test_invite_adds_member_with_system_message_and_notifies_all(env):
    an, binh, cuong = await three_friends(env)
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh"])
    )
    env.notifier.clear()
    out = await conversations.invite(env.ctx, env.db, an, group.id, "cuong")
    assert "cuong" in out.members
    assert out.last_message.text == "An đã mời Cuong vào nhóm"
    assert env.notifier.recipients("conv.update") == {an.id, binh.id, cuong.id}
    assert env.notifier.recipients("msg.new") == {an.id, binh.id, cuong.id}
    with pytest.raises(Conflict):
        await conversations.invite(env.ctx, env.db, an, group.id, "cuong")


async def test_only_members_can_invite(env):
    an, binh, cuong = await three_friends(env)
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh"])
    )
    await env.befriend(cuong, binh)
    with pytest.raises(Forbidden):
        await conversations.invite(env.ctx, env.db, cuong, group.id, "binh")


async def test_leave_group_system_message_and_owner_transfer(env):
    an, binh, cuong = await three_friends(env)
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh", "cuong"])
    )
    env.notifier.clear()
    await conversations.leave_group(env.ctx, env.db, an, group.id)
    assert env.notifier.recipients("conv.update") == {binh.id, cuong.id}
    history = await messages.history(env.ctx, env.db, binh, group.id)
    assert history[-1].kind == "system" and history[-1].text == "An đã rời nhóm"
    listed = await conversations.list_conversations(env.ctx, env.db, an)
    assert [c.id for c in listed] == []
    conv = await env.db.get(Conversation, group.id)
    assert conv.owner_id in (binh.id, cuong.id)
    with pytest.raises(Forbidden):
        await conversations.leave_group(env.ctx, env.db, an, group.id)


# --- phòng ------------------------------------------------------------------


async def test_default_rooms_listed_and_filtered_by_category(env):
    an = await env.user("an")
    rooms = await conversations.list_rooms(env.ctx, env.db, an)
    assert len(rooms) == 6
    local = await conversations.list_rooms(env.ctx, env.db, an, "Địa phương")
    assert {r.name for r in local} == {"Quán cà phê Hà Nội", "Sài Gòn đêm"}
    assert all(r.member_count == 0 and r.online_count == 0 for r in rooms)


async def test_create_room_creator_joins_and_duplicate_name_conflicts(env):
    an = await env.user("an")
    out = await conversations.create_room(
        env.ctx, env.db, an, RoomCreateIn(name="Phòng mới", category="Chung")
    )
    assert out.kind == "room" and out.members == ["an"]
    with pytest.raises(Conflict):
        await conversations.create_room(
            env.ctx, env.db, an, RoomCreateIn(name="phòng MỚI")
        )


async def test_join_room_announces_and_returns_members(env):
    an, binh = await env.user("an", online=True), await env.user("binh")
    room = await conversations.create_room(
        env.ctx, env.db, an, RoomCreateIn(name="Phòng X")
    )
    env.notifier.clear()
    joined = await conversations.join_room(env.ctx, env.db, binh, room.id)
    assert {u.username for u in joined.members} == {"an", "binh"}
    assert {u.username: u.status for u in joined.members}["an"] == "online"
    assert joined.conversation.last_message.text == "Binh đã vào phòng"
    data = env.notifier.frames("room.presence", an.id)[0]["data"]
    assert data == {"conv_id": room.id, "username": "binh", "joined": True}
    assert env.notifier.recipients("room.presence") == {an.id}
    # người vào nhận conv.update; thành viên khác nhận room.presence + msg.new
    assert env.notifier.recipients("conv.update") == {binh.id}
    assert env.notifier.recipients("msg.new") == {an.id}
    # vào lại: không sinh thêm tin hay sự kiện
    env.notifier.clear()
    await conversations.join_room(env.ctx, env.db, binh, room.id)
    assert env.notifier.sent == []


async def test_leave_room_notifies_remaining_members(env):
    an, binh = await env.user("an"), await env.user("binh")
    room = await conversations.create_room(
        env.ctx, env.db, an, RoomCreateIn(name="Phòng Y")
    )
    await conversations.join_room(env.ctx, env.db, binh, room.id)
    env.notifier.clear()
    await conversations.leave_room(env.ctx, env.db, binh, room.id)
    data = env.notifier.frames("room.presence", an.id)[0]["data"]
    assert data["joined"] is False and data["username"] == "binh"
    with pytest.raises(Forbidden):
        await conversations.leave_room(env.ctx, env.db, binh, room.id)
    with pytest.raises(NotFound):
        await conversations.join_room(env.ctx, env.db, binh, 99999)


async def test_online_count_ignores_invisible_and_offline(env):
    an = await env.user("an", online=True)
    binh = await env.user("binh", online=True)
    cuong = await env.user("cuong", online=True)
    dung = await env.user("dung")
    room = await conversations.create_room(
        env.ctx, env.db, an, RoomCreateIn(name="Phòng Z")
    )
    for u in (binh, cuong, dung):
        await conversations.join_room(env.ctx, env.db, u, room.id)
    env.ctx.presence.set_status(cuong.id, "invisible")
    stats = {r.id: r for r in await conversations.list_rooms(env.ctx, env.db, an)}
    assert stats[room.id].member_count == 4
    assert stats[room.id].online_count == 2  # an, binh (cuong ẩn, dung offline)


# --- danh sách hội thoại ----------------------------------------------------


async def test_list_conversations_sorted_by_latest_message_with_unread(env):
    an, binh, cuong = await three_friends(env)
    dm_b = await conversations.open_dm(env.ctx, env.db, an, "binh")
    dm_c = await conversations.open_dm(env.ctx, env.db, an, "cuong")
    await messages.send_message(env.ctx, env.db, binh, dm_b.id, "chào")
    await messages.send_message(env.ctx, env.db, cuong, dm_c.id, "hello")
    await messages.send_message(env.ctx, env.db, cuong, dm_c.id, "hello 2")
    listed = await conversations.list_conversations(env.ctx, env.db, an)
    assert [c.id for c in listed] == [dm_c.id, dm_b.id]
    assert [c.unread for c in listed] == [2, 1]
    assert listed[0].last_message.text == "hello 2"
    # tin do chính mình gửi không tính chưa đọc
    await messages.send_message(env.ctx, env.db, an, dm_b.id, "ừ")
    listed = await conversations.list_conversations(env.ctx, env.db, an)
    assert listed[0].id == dm_b.id and listed[0].unread == 0


# --- bổ sung sau review T2 ----------------------------------------------------


async def test_deleting_empty_group_cleans_all_rows(env):
    an = await env.user("an")
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="một mình", members=[])
    )
    await messages.send_message(env.ctx, env.db, an, group.id, "alo")
    await conversations.leave_group(env.ctx, env.db, an, group.id)
    for model, column in (
        (Conversation, Conversation.id),
        (Member, Member.conv_id),
        (Message, Message.conv_id),
    ):
        count = await env.db.scalar(
            select(func.count()).select_from(model).where(column == group.id)
        )
        assert count == 0, model.__name__


async def test_join_room_rejects_group_and_dm_ids(env):
    an, binh, _ = await three_friends(env)
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh"])
    )
    dm = await conversations.open_dm(env.ctx, env.db, an, "binh")
    for conv_id in (group.id, dm.id):
        with pytest.raises(NotFound):
            await conversations.join_room(env.ctx, env.db, an, conv_id)


async def test_invite_into_dm_or_room_is_not_found(env):
    an, binh, cuong = await three_friends(env)
    dm = await conversations.open_dm(env.ctx, env.db, an, "binh")
    room = await conversations.create_room(
        env.ctx, env.db, an, RoomCreateIn(name="Phòng riêng")
    )
    for conv_id in (dm.id, room.id):
        with pytest.raises(NotFound):
            await conversations.invite(env.ctx, env.db, an, conv_id, "cuong")


async def test_invite_requires_friendship_with_inviter(env):
    an, binh, _ = await three_friends(env)
    dung = await env.user("dung")
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh"])
    )
    with pytest.raises(Forbidden):
        await conversations.invite(env.ctx, env.db, an, group.id, "dung")
    assert dung.id


async def test_leave_group_by_non_member_is_forbidden(env):
    an, binh, cuong = await three_friends(env)
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh"])
    )
    with pytest.raises(Forbidden):
        await conversations.leave_group(env.ctx, env.db, cuong, group.id)
    with pytest.raises(NotFound):
        await conversations.leave_group(env.ctx, env.db, an, 99999)


async def test_open_dm_with_self_is_bad_request(env):
    an = await env.user("an")
    with pytest.raises(BadRequest):
        await conversations.open_dm(env.ctx, env.db, an, "an")


async def test_leave_group_and_room_send_conv_removed_to_leaver_only(env):
    an, binh, _ = await three_friends(env)
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh"])
    )
    room = await conversations.create_room(
        env.ctx, env.db, an, RoomCreateIn(name="Phòng R")
    )
    await conversations.join_room(env.ctx, env.db, binh, room.id)
    env.notifier.clear()
    await conversations.leave_group(env.ctx, env.db, binh, group.id)
    assert env.notifier.frames("conv.removed") == [
        {"type": "conv.removed", "data": {"conv_id": group.id}}
    ]
    assert env.notifier.recipients("conv.removed") == {binh.id}
    env.notifier.clear()
    await conversations.leave_room(env.ctx, env.db, binh, room.id)
    assert env.notifier.recipients("conv.removed") == {binh.id}
    # phòng: người còn lại nhận room.presence + msg.new, không có conv.update
    assert env.notifier.recipients("room.presence") == {an.id}
    assert env.notifier.recipients("msg.new") == {an.id}
    assert env.notifier.frames("conv.update") == []


async def test_last_member_leaving_group_still_gets_conv_removed(env):
    an = await env.user("an")
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=[])
    )
    env.notifier.clear()
    await conversations.leave_group(env.ctx, env.db, an, group.id)
    assert env.notifier.recipients("conv.removed") == {an.id}


async def test_joining_busy_room_sends_exactly_one_conv_update(env):
    owner = await env.user("chu")
    room = await conversations.create_room(
        env.ctx, env.db, owner, RoomCreateIn(name="Phòng đông")
    )
    for i in range(8):
        u = await env.user(f"u{i}")
        await conversations.join_room(env.ctx, env.db, u, room.id)
    newcomer = await env.user("moi")
    env.notifier.clear()
    await conversations.join_room(env.ctx, env.db, newcomer, room.id)
    updates = env.notifier.frames("conv.update")
    assert len(updates) == 1
    assert env.notifier.recipients("conv.update") == {newcomer.id}
    assert len(env.notifier.recipients("room.presence")) == 9
    assert newcomer.id not in env.notifier.recipients("msg.new")


async def test_events_are_emitted_after_commit(tmp_path):
    """Khi notifier chạy, một phiên *khác* đã đọc được dữ liệu vừa ghi."""
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'commit.db'}")
    await init_db(engine)
    factory = create_session_factory(engine)
    seen: list[int] = []

    async with factory() as db:
        env = Env(db)
        an, binh = await env.user("an"), await env.user("binh")
        await env.befriend(an, binh)
        dm = await conversations.open_dm(env.ctx, db, an, "binh")

        async def hook(user_ids, frame):
            if frame["type"] != "msg.new":
                return
            async with factory() as other:  # phiên/kết nối khác
                msg_id = frame["data"]["message"]["id"]
                stmt = select(func.count()).where(Message.id == msg_id)
                seen.append(await other.scalar(stmt))

        env.notifier.hook = hook
        await messages.send_message(env.ctx, db, an, dm.id, "xin chào")
        group = await conversations.create_group(
            env.ctx, db, an, GroupCreateIn(name="g", members=["binh"])
        )
    await engine.dispose()
    assert seen == [1, 1] and group.id


async def test_invite_race_on_member_primary_key_is_conflict(env, monkeypatch):
    an, binh, cuong = await three_friends(env)
    group = await conversations.create_group(
        env.ctx, env.db, an, GroupCreateIn(name="g", members=["binh"])
    )
    await conversations.invite(env.ctx, env.db, an, group.id, "cuong")
    env.db.expunge_all()  # giả lập: phiên này chưa biết cuong đã vào nhóm

    real_is_member = conversations._is_member

    async def not_member(db, conv_id, user_id):  # chỉ "quên" cuong
        return False if user_id == cuong.id else await real_is_member(
            db, conv_id, user_id
        )

    monkeypatch.setattr(conversations, "_is_member", not_member)
    with pytest.raises(Conflict):
        await conversations.invite(env.ctx, env.db, an, group.id, "cuong")
    # giao dịch vẫn dùng được sau lỗi
    assert await env.db.scalar(select(func.count()).select_from(Member)) >= 3


async def test_join_room_race_is_idempotent(env, monkeypatch):
    an, binh = await env.user("an"), await env.user("binh")
    room = await conversations.create_room(
        env.ctx, env.db, an, RoomCreateIn(name="Phòng đua")
    )
    await conversations.join_room(env.ctx, env.db, binh, room.id)
    env.db.expunge_all()
    env.notifier.clear()

    async def not_member(*_args):
        return False

    monkeypatch.setattr(conversations, "_is_member", not_member)
    again = await conversations.join_room(env.ctx, env.db, binh, room.id)
    assert {u.username for u in again.members} == {"an", "binh"}
    assert env.notifier.sent == []


async def test_create_dm_race_returns_existing_and_stays_atomic(env):
    an, binh = await env.user("an"), await env.user("binh")
    first = await conversations._create_dm(env.db, "1:2", an, binh)
    second = await conversations._create_dm(env.db, "1:2", an, binh)
    assert first.id == second.id
    members = await env.db.scalar(
        select(func.count()).select_from(Member).where(Member.conv_id == first.id)
    )
    convs = await env.db.scalar(
        select(func.count()).select_from(Conversation).where(Conversation.kind == "dm")
    )
    assert members == 2 and convs == 1
