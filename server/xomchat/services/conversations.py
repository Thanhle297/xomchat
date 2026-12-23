"""Hội thoại: tin nhắn riêng (dm), nhóm tự tạo (group) và phòng cộng đồng (room)."""

from __future__ import annotations

import unicodedata
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import BadRequest, Conflict, Forbidden, NotFound
from ..models import Conversation, Member, Message, User
from ..schemas import (
    ConversationOut,
    GroupCreateIn,
    MessageOut,
    RoomCreateIn,
    RoomJoinOut,
    RoomOut,
)
from .common import (
    are_friends,
    dump,
    emit,
    friend_ids,
    latest_message_id,
    member_ids,
    release,
    require_user,
    store_message,
    to_message_out,
    user_out,
)
from .context import ServiceContext

# --- Dựng ConversationOut (gom truy vấn, tránh N+1) -------------------------


async def _load_members(
    db: AsyncSession, conv_ids: list[int]
) -> dict[int, list[User]]:
    """Thành viên (đối tượng User) của từng hội thoại, theo thứ tự tham gia."""
    stmt = (
        select(Member.conv_id, User)
        .join(User, User.id == Member.user_id)
        .where(Member.conv_id.in_(conv_ids))
        .order_by(Member.joined_at, User.id)
    )
    result: dict[int, list[User]] = defaultdict(list)
    for conv_id, user in (await db.execute(stmt)).all():
        result[conv_id].append(user)
    return result


async def _load_last_messages(
    db: AsyncSession, conv_ids: list[int]
) -> dict[int, MessageOut]:
    """Tin mới nhất của từng hội thoại (một truy vấn cho tất cả)."""
    latest = (
        select(func.max(Message.id))
        .where(Message.conv_id.in_(conv_ids))
        .group_by(Message.conv_id)
    )
    stmt = (
        select(Message, User.username)
        .outerjoin(User, User.id == Message.sender_id)
        .where(Message.id.in_(latest))
    )
    rows = (await db.execute(stmt)).all()
    return {m.conv_id: to_message_out(m, sender) for m, sender in rows}


async def _load_unread(
    db: AsyncSession, conv_ids: list[int], user_ids: list[int]
) -> dict[tuple[int, int], int]:
    """Số tin chưa đọc theo (conv_id, user_id).

    Chưa đọc = tin có ``id > last_read_id`` do người khác gửi; tin hệ thống
    không tính để "X đã vào phòng" không làm nhảy badge.
    """
    stmt = (
        select(Message.conv_id, Member.user_id, func.count())
        .join(Member, Member.conv_id == Message.conv_id)
        .where(
            Message.conv_id.in_(conv_ids),
            Member.user_id.in_(user_ids),
            Message.id > Member.last_read_id,
            Message.kind != "system",
            Message.sender_id.is_distinct_from(Member.user_id),
        )
        .group_by(Message.conv_id, Member.user_id)
    )
    return {(c, u): n for c, u, n in (await db.execute(stmt)).all()}


def _assemble(
    conv: Conversation,
    members: list[User],
    last: MessageOut | None,
    unread: int,
    viewer_id: int,
) -> ConversationOut:
    """Ghép ``ConversationOut``; với dm, tên hội thoại là tên người kia."""
    name = conv.name
    if conv.kind == "dm":
        other = next((u for u in members if u.id != viewer_id), None)
        name = other.display_name if other else conv.name
    return ConversationOut(
        id=conv.id,
        kind=conv.kind,
        name=name,
        topic=conv.topic,
        category=conv.category,
        members=[u.username for u in members],
        last_message=last,
        unread=unread,
    )


async def build_outs(
    db: AsyncSession, convs: list[Conversation], viewer_ids: list[int]
) -> dict[tuple[int, int], ConversationOut]:
    """Dựng ``ConversationOut`` cho mọi cặp (hội thoại, người xem).

    Chỉ 3 truy vấn bất kể số hội thoại/người xem; khoá kết quả là
    ``(conv_id, viewer_id)``.
    """
    if not convs or not viewer_ids:
        return {}
    conv_ids = [c.id for c in convs]
    members = await _load_members(db, conv_ids)
    last = await _load_last_messages(db, conv_ids)
    unread = await _load_unread(db, conv_ids, viewer_ids)
    return {
        (c.id, v): _assemble(
            c, members[c.id], last.get(c.id), unread.get((c.id, v), 0), v
        )
        for c in convs
        for v in viewer_ids
    }


async def to_conversation_out(
    db: AsyncSession, conv: Conversation, viewer: User
) -> ConversationOut:
    """``ConversationOut`` của một hội thoại nhìn từ ``viewer``."""
    outs = await build_outs(db, [conv], [viewer.id])
    return outs[(conv.id, viewer.id)]


async def _notify_update(
    ctx: ServiceContext,
    db: AsyncSession,
    conv: Conversation,
    user_ids: list[int] | None = None,
) -> None:
    """Đẩy ``conv.update`` (mỗi người một bản, vì ``unread``/tên dm khác nhau)."""
    ids = user_ids if user_ids is not None else await member_ids(db, conv.id)
    outs = await build_outs(db, [conv], ids)
    await release(db)
    for uid in ids:
        data = {"conversation": dump(outs[(conv.id, uid)])}
        await emit(ctx, [uid], "conv.update", data)


async def _announce(
    ctx: ServiceContext, db: AsyncSession, conv: Conversation, msg: MessageOut
) -> None:
    """Báo thay đổi nhóm/phòng tới mọi thành viên: ``conv.update`` rồi ``msg.new``
    cho tin hệ thống (để cửa sổ đang mở hiện dòng thông báo)."""
    ids = await member_ids(db, conv.id)
    await _notify_update(ctx, db, conv, ids)
    await emit(ctx, ids, "msg.new", {"message": dump(msg)})


async def _emit_removed(ctx: ServiceContext, actor: User, conv_id: int) -> None:
    """Báo ``conv.removed`` tới mọi kết nối (mọi tab) của người vừa rời."""
    await emit(ctx, [actor.id], "conv.removed", {"conv_id": conv_id})


async def _get_conv(db: AsyncSession, conv_id: int, kind: str) -> Conversation:
    """Lấy hội thoại đúng loại ``kind``, nếu không thì ``NotFound``."""
    conv = await db.get(Conversation, conv_id)
    if conv is None or conv.kind != kind:
        label = {"group": "nhóm", "room": "phòng"}.get(kind, "hội thoại")
        raise NotFound(f"Không tìm thấy {label} này.")
    return conv


async def _is_member(db: AsyncSession, conv_id: int, user_id: int) -> bool:
    return await db.get(Member, (conv_id, user_id)) is not None


async def _try_add_member(db: AsyncSession, conv_id: int, user_id: int) -> bool:
    """Thêm thành viên mới (đã đọc hết lịch sử hiện có). False nếu có yêu cầu
    song song đã thêm người này trước (vi phạm khoá chính); khi đó chỉ savepoint
    bị huỷ, phần còn lại của giao dịch vẫn dùng được."""
    last_id = await latest_message_id(db, conv_id)
    try:
        async with db.begin_nested():
            db.add(Member(conv_id=conv_id, user_id=user_id, last_read_id=last_id))
            await db.flush()
    except IntegrityError:
        return False
    return True


# --- Tin nhắn riêng ----------------------------------------------------------


def _dm_key(a_id: int, b_id: int) -> str:
    """Khoá duy nhất của cặp dm: ``"<id nhỏ>:<id lớn>"``."""
    return f"{min(a_id, b_id)}:{max(a_id, b_id)}"


async def open_dm(
    ctx: ServiceContext, db: AsyncSession, actor: User, username: str
) -> ConversationOut:
    """Mở (hoặc tạo) hội thoại 1-1 với một người bạn; mở lại trả cùng hội thoại.

    Hội thoại mới tạo được báo tới người kia bằng ``conv.update`` để tin nhắn
    đầu tiên của ``actor`` không đến với một hội thoại client chưa biết.
    """
    other = await require_user(db, username)
    if other.id == actor.id:
        raise BadRequest("Bạn không thể nhắn tin riêng cho chính mình.")
    if not await are_friends(db, actor.id, other.id):
        raise Forbidden("Chỉ nhắn tin riêng được với bạn bè.")
    key = _dm_key(actor.id, other.id)
    conv = await db.scalar(select(Conversation).where(Conversation.dm_key == key))
    created = conv is None
    if created:
        conv = await _create_dm(db, key, actor, other)
    out = await to_conversation_out(db, conv, actor)
    if created:
        await _notify_update(ctx, db, conv, [other.id])
    return out


async def _create_dm(
    db: AsyncSession, key: str, a: User, b: User
) -> Conversation:
    """Tạo dm cùng hai thành viên trong *một* giao dịch.

    Hội thoại và 2 ``Member`` nằm chung một savepoint nên hoặc có đủ, hoặc không
    có gì. Nếu yêu cầu song song đã tạo trước (vi phạm ``dm_key`` UNIQUE hoặc
    khoá chính ``members``) thì bỏ phần của mình và trả dm đã có.
    """
    conv = Conversation(kind="dm", dm_key=key)
    try:
        async with db.begin_nested():
            db.add(conv)
            await db.flush()
            db.add_all(Member(conv_id=conv.id, user_id=u.id) for u in (a, b))
            await db.flush()
    except IntegrityError:
        existing = await db.scalar(
            select(Conversation).where(Conversation.dm_key == key)
        )
        if existing is None:
            raise Conflict("Không tạo được hội thoại, hãy thử lại.") from None
        return existing
    await db.commit()
    return conv


# --- Nhóm riêng --------------------------------------------------------------


async def _resolve_friends(
    db: AsyncSession, actor: User, usernames: list[str]
) -> list[User]:
    """Đổi danh sách username thành User; mỗi người phải là bạn của ``actor``."""
    friends = set(await friend_ids(db, actor.id))
    result: list[User] = []
    for name in dict.fromkeys(usernames):  # bỏ trùng, giữ thứ tự
        user = await require_user(db, name)
        if user.id == actor.id:
            continue
        if user.id not in friends:
            raise Forbidden(f"{user.display_name} không phải là bạn của bạn.")
        result.append(user)
    return result


async def create_group(
    ctx: ServiceContext, db: AsyncSession, actor: User, data: GroupCreateIn
) -> ConversationOut:
    """Tạo nhóm; người tạo là ``owner``, các thành viên phải là bạn của người tạo.

    Sinh tin hệ thống "X đã tạo nhóm"; mọi thành viên nhận ``conv.update``.
    """
    friends = await _resolve_friends(db, actor, data.members)
    conv = Conversation(kind="group", name=data.name, owner_id=actor.id)
    db.add(conv)
    await db.flush()
    db.add(Member(conv_id=conv.id, user_id=actor.id, role="owner"))
    db.add_all(Member(conv_id=conv.id, user_id=u.id) for u in friends)
    msg = await store_message(
        db, conv.id, None, "system", f"{actor.display_name} đã tạo nhóm"
    )
    await db.commit()
    await _announce(ctx, db, conv, msg)
    return await to_conversation_out(db, conv, actor)


async def invite(
    ctx: ServiceContext, db: AsyncSession, actor: User, conv_id: int, username: str
) -> ConversationOut:
    """Mời bạn của ``actor`` vào nhóm (chỉ thành viên mới được mời).

    Thành viên cũ và mới đều nhận ``conv.update``; người mới coi như đã đọc
    phần lịch sử có sẵn.
    """
    conv = await _get_conv(db, conv_id, "group")
    if not await _is_member(db, conv.id, actor.id):
        raise Forbidden("Chỉ thành viên của nhóm mới được mời người khác.")
    target = await require_user(db, username)
    if await _is_member(db, conv.id, target.id):
        raise Conflict(f"{target.display_name} đã ở trong nhóm.")
    if not await are_friends(db, actor.id, target.id):
        raise Forbidden(f"{target.display_name} không phải là bạn của bạn.")
    if not await _try_add_member(db, conv.id, target.id):
        raise Conflict(f"{target.display_name} đã ở trong nhóm.")
    text = f"{actor.display_name} đã mời {target.display_name} vào nhóm"
    msg = await store_message(db, conv.id, None, "system", text)
    await db.commit()
    await _announce(ctx, db, conv, msg)
    return await to_conversation_out(db, conv, actor)


async def leave_group(
    ctx: ServiceContext, db: AsyncSession, actor: User, conv_id: int
) -> None:
    """Rời nhóm. Người rời nhận ``conv.removed``; còn lại nhận tin hệ thống +
    ``conv.update``; chủ nhóm rời thì quyền chủ chuyển cho người vào sớm nhất;
    nhóm hết người thì bị xoá."""
    conv = await _get_conv(db, conv_id, "group")
    member = await db.get(Member, (conv.id, actor.id))
    if member is None:
        raise Forbidden("Bạn không phải thành viên của nhóm này.")
    was_owner = member.role == "owner"
    await db.delete(member)
    await db.flush()
    remaining = await member_ids(db, conv.id)
    if not remaining:  # nhóm rỗng: xoá hẳn, members/messages xoá theo CASCADE
        await db.delete(conv)
        await db.commit()
        await _emit_removed(ctx, actor, conv_id)
        return
    if was_owner:
        await _transfer_ownership(db, conv)
    msg = await store_message(
        db, conv.id, None, "system", f"{actor.display_name} đã rời nhóm"
    )
    await db.commit()
    await _emit_removed(ctx, actor, conv_id)
    await _announce(ctx, db, conv, msg)


async def _transfer_ownership(db: AsyncSession, conv: Conversation) -> None:
    """Giao quyền chủ nhóm cho thành viên vào sớm nhất còn lại."""
    stmt = (
        select(Member)
        .where(Member.conv_id == conv.id)
        .order_by(Member.joined_at, Member.user_id)
        .limit(1)
    )
    heir = await db.scalar(stmt)
    heir.role = "owner"
    conv.owner_id = heir.user_id


# --- Phòng cộng đồng -----------------------------------------------------------


async def list_rooms(
    ctx: ServiceContext,
    db: AsyncSession,
    actor: User,
    category: str | None = None,
) -> list[RoomOut]:
    """Danh sách phòng (lọc theo ``category`` nếu có) kèm số thành viên và số
    người đang online (đã kết nối, không tính người ẩn mình)."""
    stmt = select(Conversation).where(Conversation.kind == "room")
    if category:
        stmt = stmt.where(Conversation.category == category)
    stmt = stmt.order_by(Conversation.category, Conversation.name)
    rooms = (await db.scalars(stmt)).all()
    ids = [r.id for r in rooms]
    total = await _count_members(db, ids)
    online = await _count_members(db, ids, ctx.presence.visible_online_ids())
    return [
        RoomOut(id=r.id, name=r.name, topic=r.topic, category=r.category,
                online_count=online.get(r.id, 0), member_count=total.get(r.id, 0))
        for r in rooms
    ]


async def _count_members(
    db: AsyncSession, conv_ids: list[int], only_users: list[int] | None = None
) -> dict[int, int]:
    """Đếm thành viên theo phòng; ``only_users`` giới hạn trong tập user cho trước."""
    if not conv_ids or only_users == []:
        return {}
    stmt = select(Member.conv_id, func.count()).where(Member.conv_id.in_(conv_ids))
    if only_users is not None:
        stmt = stmt.where(Member.user_id.in_(only_users))
    return dict((await db.execute(stmt.group_by(Member.conv_id))).all())


def _room_key(name: str) -> str:
    """Khoá so trùng tên phòng: chuẩn NFC, không phân biệt hoa thường (Unicode).

    ``lower()`` của SQLite chỉ đổi được chữ ASCII nên phải so trong Python.
    """
    return unicodedata.normalize("NFC", name).casefold()


async def _room_name_taken(db: AsyncSession, conv: Conversation) -> bool:
    """Có phòng *khác* ``conv`` trùng tên hay không."""
    stmt = select(Conversation.name).where(
        Conversation.kind == "room", Conversation.id != conv.id
    )
    key = _room_key(conv.name)
    return any(_room_key(n) == key for n in (await db.scalars(stmt)).all())


async def create_room(
    ctx: ServiceContext, db: AsyncSession, actor: User, data: RoomCreateIn
) -> ConversationOut:
    """Tạo phòng công khai; người tạo là chủ phòng và tự tham gia.

    Tên phòng không được trùng (không phân biệt hoa thường) với phòng khác.
    """
    conv = Conversation(kind="room", name=data.name, topic=data.topic,
                        category=data.category, owner_id=actor.id)
    db.add(conv)
    await db.flush()  # giữ khoá ghi trước khi so tên, chặn tạo trùng song song
    if await _room_name_taken(db, conv):
        await db.rollback()
        raise Conflict("Đã có phòng trùng tên này.")
    db.add(Member(conv_id=conv.id, user_id=actor.id, role="owner"))
    await db.commit()
    return await to_conversation_out(db, conv, actor)


async def join_room(
    ctx: ServiceContext, db: AsyncSession, actor: User, conv_id: int
) -> RoomJoinOut:
    """Vào phòng (idempotent: đã ở trong phòng thì chỉ trả lại thông tin).

    Lần đầu: sinh tin hệ thống "X đã vào phòng". Người vào nhận ``conv.update``;
    thành viên khác chỉ nhận ``room.presence`` + ``msg.new`` (không gửi
    ``conv.update`` cho cả phòng để tránh bùng nổ O(N^2) ở phòng đông).
    """
    conv = await _get_conv(db, conv_id, "room")
    joined = not await _is_member(db, conv.id, actor.id) and await _try_add_member(
        db, conv.id, actor.id
    )
    if joined:  # False khi đã ở trong phòng hoặc yêu cầu song song vào trước
        msg = await store_message(
            db, conv.id, None, "system", f"{actor.display_name} đã vào phòng"
        )
        await db.commit()
        await _notify_update(ctx, db, conv, [actor.id])
        await _announce_room_change(ctx, db, conv, actor, msg, joined=True)
    return await _room_join_out(ctx, db, conv, actor)


async def _room_join_out(
    ctx: ServiceContext, db: AsyncSession, conv: Conversation, actor: User
) -> RoomJoinOut:
    members = (await _load_members(db, [conv.id]))[conv.id]
    return RoomJoinOut(
        conversation=await to_conversation_out(db, conv, actor),
        members=[user_out(ctx, u, actor.id) for u in members],
    )


async def _announce_room_change(
    ctx: ServiceContext,
    db: AsyncSession,
    conv: Conversation,
    actor: User,
    msg: MessageOut,
    joined: bool,
) -> None:
    """Báo có người vào/rời phòng tới các thành viên *khác*: ``room.presence``
    rồi ``msg.new`` (tin hệ thống). Không gửi ``conv.update``."""
    others = [uid for uid in await member_ids(db, conv.id) if uid != actor.id]
    await release(db)
    data = {"conv_id": conv.id, "username": actor.username, "joined": joined}
    await emit(ctx, others, "room.presence", data)
    await emit(ctx, others, "msg.new", {"message": dump(msg)})


async def leave_room(
    ctx: ServiceContext, db: AsyncSession, actor: User, conv_id: int
) -> None:
    """Rời phòng. Người rời nhận ``conv.removed``; thành viên còn lại nhận
    ``room.presence`` (joined=false) + ``msg.new``. Phòng không bị xoá khi vắng."""
    conv = await _get_conv(db, conv_id, "room")
    member = await db.get(Member, (conv.id, actor.id))
    if member is None:
        raise Forbidden("Bạn chưa tham gia phòng này.")
    await db.delete(member)
    msg = await store_message(
        db, conv.id, None, "system", f"{actor.display_name} đã rời phòng"
    )
    await db.commit()
    await _emit_removed(ctx, actor, conv.id)
    await _announce_room_change(ctx, db, conv, actor, msg, joined=False)


# --- Danh sách hội thoại ---------------------------------------------------------


async def list_conversations(
    ctx: ServiceContext, db: AsyncSession, actor: User
) -> list[ConversationOut]:
    """Mọi hội thoại ``actor`` tham gia (dm, nhóm, phòng), tin mới nhất lên đầu.

    Hội thoại chưa có tin xếp theo thời điểm tạo.
    """
    stmt = (
        select(Conversation)
        .join(Member, Member.conv_id == Conversation.id)
        .where(Member.user_id == actor.id)
    )
    convs = list((await db.scalars(stmt)).all())
    outs = await build_outs(db, convs, [actor.id])
    created = {c.id: c.created_at for c in convs}

    def recency(out: ConversationOut):
        when = out.last_message.created_at if out.last_message else created[out.id]
        return (when, out.id)

    return sorted((outs[(c.id, actor.id)] for c in convs), key=recency, reverse=True)
