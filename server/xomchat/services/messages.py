"""Tin nhắn: gửi, lịch sử, đánh dấu đã đọc, BUZZ và "đang gõ"."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import BadRequest, RateLimited
from ..models import Conversation, Member, Message, User
from ..ratelimit import TokenBucket
from ..schemas import MessageIn, MessageOut
from .common import (
    dump,
    emit,
    latest_message_id,
    release,
    require_member_ids,
    store_message,
    to_message_out,
    validate,
)
from .context import ServiceContext

DEFAULT_HISTORY_LIMIT = 50
MAX_HISTORY_LIMIT = 100


def _check_rate(ctx: ServiceContext, user_id: int) -> None:
    """Token bucket theo user (tạo lười khi user gửi tin đầu tiên)."""
    bucket = ctx.msg_buckets.get(user_id)
    if bucket is None:
        s = ctx.settings
        bucket = TokenBucket(s.msg_rate, s.msg_burst, ctx.clock)
        ctx.msg_buckets[user_id] = bucket
    if not bucket.allow():
        raise RateLimited("Bạn gửi tin quá nhanh, hãy chậm lại một chút.")


async def send_message(
    ctx: ServiceContext,
    db: AsyncSession,
    actor: User,
    conv_id: int,
    text: str,
    client_msg_id: str | None = None,
) -> MessageOut:
    """Gửi tin văn bản.

    Thứ tự: kiểm tra nội dung -> giới hạn tốc độ -> kiểm tra thành viên (không
    phải thành viên -> ``Forbidden``) -> lưu và commit -> phát ``msg.new`` tới
    *mọi* thành viên, kể cả người gửi (để các tab khác của họ cũng thấy).
    """
    body = validate(MessageIn, text=text, client_msg_id=client_msg_id)
    _check_rate(ctx, actor.id)
    members = await require_member_ids(db, conv_id, actor)
    out = await store_message(
        db, conv_id, actor, "text", body.text, body.client_msg_id
    )
    await db.commit()
    await emit(ctx, members, "msg.new", {"message": dump(out)})
    return out


async def history(
    ctx: ServiceContext,
    db: AsyncSession,
    actor: User,
    conv_id: int,
    before_id: int | None = None,
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> list[MessageOut]:
    """Lịch sử tin theo trang: ``limit`` tin ngay trước ``before_id`` (hoặc mới
    nhất nếu không truyền), trả theo thứ tự tăng dần của id."""
    await require_member_ids(db, conv_id, actor)
    limit = max(1, min(limit, MAX_HISTORY_LIMIT))
    stmt = (
        select(Message, User.username)
        .outerjoin(User, User.id == Message.sender_id)
        .where(Message.conv_id == conv_id)
        .order_by(Message.id.desc())
        .limit(limit)
    )
    if before_id is not None:
        stmt = stmt.where(Message.id < before_id)
    rows = (await db.execute(stmt)).all()
    return [to_message_out(m, sender) for m, sender in reversed(rows)]


async def mark_read(
    ctx: ServiceContext, db: AsyncSession, actor: User, conv_id: int, last_id: int
) -> None:
    """Đánh dấu đã đọc tới ``last_id``. Mốc chỉ tăng (không giảm) và không vượt
    quá tin mới nhất hiện có, để không "nuốt" tin sẽ đến sau."""
    await require_member_ids(db, conv_id, actor)
    member = await db.get(Member, (conv_id, actor.id))
    target = min(last_id, await latest_message_id(db, conv_id))
    if target > member.last_read_id:
        member.last_read_id = target
        await db.commit()


async def buzz(
    ctx: ServiceContext, db: AsyncSession, actor: User, conv_id: int
) -> MessageOut:
    """Gọi BUZZ (rung cửa sổ) người kia trong dm.

    Chỉ dm (nhóm/phòng -> ``BadRequest``); mỗi người gửi cách nhau tối thiểu
    ``buzz_cooldown`` giây (``RateLimited``). Lưu tin kind ``buzz``, phát
    ``buzz`` cho người kia và ``msg.new`` cho cả hai.
    """
    members = await require_member_ids(db, conv_id, actor)
    conv = await db.get(Conversation, conv_id)
    if conv.kind != "dm":
        raise BadRequest("BUZZ chỉ dùng được trong tin nhắn riêng.")
    if not ctx.buzz_cooldown.try_acquire(actor.id):
        raise RateLimited("Bạn vừa BUZZ xong, hãy đợi một lát.")
    out = await store_message(db, conv_id, actor, "buzz", "BUZZ!")
    await db.commit()
    others = [uid for uid in members if uid != actor.id]
    await emit(ctx, others, "buzz", {"conv_id": conv_id, "from": actor.username})
    await emit(ctx, members, "msg.new", {"message": dump(out)})
    return out


async def typing(
    ctx: ServiceContext, db: AsyncSession, actor: User, conv_id: int, is_typing: bool
) -> None:
    """Báo "đang gõ" tới các thành viên khác. Không lưu CSDL."""
    members = await require_member_ids(db, conv_id, actor)
    await release(db)
    data = {
        "conv_id": conv_id,
        "username": actor.username,
        "is_typing": bool(is_typing),
    }
    await emit(ctx, [uid for uid in members if uid != actor.id], "typing", data)


