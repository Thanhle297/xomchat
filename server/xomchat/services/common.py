"""Hàm tiện ích dùng chung giữa các module service (truy vấn nhỏ, đẩy sự kiện)."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import BadRequest, Forbidden, NotFound
from ..models import Buddy, Member, Message, User
from ..schemas import MeOut, MessageOut, UserOut

if TYPE_CHECKING:  # tránh vòng import lúc chạy
    from .context import ServiceContext

logger = logging.getLogger(__name__)
M = TypeVar("M", bound=BaseModel)


# --- Đẩy sự kiện -----------------------------------------------------------


async def emit(
    ctx: ServiceContext,
    user_ids: Iterable[int],
    event_type: str,
    data: dict[str, Any],
) -> None:
    """Đẩy sự kiện ``{"type", "data"}`` tới các user (bỏ trùng, bỏ qua nếu rỗng).

    Chỉ gọi *sau khi* đã ``commit``. Lỗi của notifier chỉ được ghi log, không
    làm hỏng nghiệp vụ vì dữ liệu đã lưu xong.
    """
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        return
    try:
        await ctx.notifier.send_to_users(ids, {"type": event_type, "data": data})
    except Exception:  # noqa: BLE001
        logger.exception("Không đẩy được sự kiện %s", event_type)


async def release(db: AsyncSession) -> None:
    """Kết thúc giao dịch để trả kết nối về pool trước khi ``emit``.

    Gửi qua WebSocket có thể chậm; nếu còn giữ kết nối thì pool sẽ cạn. An toàn
    khi mới chỉ đọc: ``expire_on_commit=False`` nên đối tượng ORM vẫn đọc được.
    """
    await db.commit()


def dump(model: BaseModel) -> dict[str, Any]:
    """Chuyển model Pydantic thành dict JSON-serializable (datetime -> ISO-8601)."""
    return model.model_dump(mode="json")


def validate(model_cls: type[M], **fields: Any) -> M:
    """Kiểm tra dữ liệu bằng schema; sai thì ném ``BadRequest`` (không để lộ
    ``ValidationError`` của Pydantic ra ngoài tầng service)."""
    try:
        return model_cls(**fields)
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(p) for p in first["loc"]) or "dữ liệu"
        raise BadRequest(f"Giá trị không hợp lệ ở '{field}': {first['msg']}") from None


# --- Người dùng và bạn bè ----------------------------------------------------


def user_out(ctx: ServiceContext, user: User, viewer_id: int | None) -> UserOut:
    """Dựng ``UserOut`` với trạng thái hiển thị đối với người xem ``viewer_id``."""
    return UserOut(
        username=user.username,
        display_name=user.display_name,
        status=ctx.presence.effective_status(user.id, viewer_id),
        status_msg=user.status_msg,
        avatar_color=user.avatar_color,
    )


def me_out(ctx: ServiceContext, user: User) -> MeOut:
    """``MeOut`` của chính ``user``: trạng thái là lựa chọn thật (kể cả
    ``invisible``). Mặc định ``online`` khi chưa từng đặt, kể cả lúc chưa mở
    WebSocket (vừa đăng ký/đăng nhập xong)."""
    return MeOut(
        username=user.username,
        display_name=user.display_name,
        status=ctx.presence.own_status(user.id),  # type: ignore[arg-type]
        status_msg=user.status_msg,
        avatar_color=user.avatar_color,
    )


async def find_user(db: AsyncSession, username: str) -> User | None:
    """Tìm user theo username (đã chuẩn hoá chữ thường)."""
    name = username.strip().lower()
    return await db.scalar(select(User).where(User.username == name))


async def require_user(db: AsyncSession, username: str) -> User:
    """Như :func:`find_user` nhưng ném ``NotFound`` nếu không có."""
    user = await find_user(db, username)
    if user is None:
        raise NotFound(f"Không tìm thấy người dùng '{username}'.")
    return user


async def friend_ids(db: AsyncSession, user_id: int) -> list[int]:
    """Id các bạn bè đã chấp nhận của ``user_id``."""
    stmt = select(Buddy.buddy_id).where(
        Buddy.user_id == user_id, Buddy.state == "accepted"
    )
    return list((await db.scalars(stmt)).all())


async def are_friends(db: AsyncSession, a_id: int, b_id: int) -> bool:
    """Hai người đã là bạn (dòng ``accepted`` theo chiều a -> b)."""
    stmt = select(Buddy.user_id).where(
        Buddy.user_id == a_id, Buddy.buddy_id == b_id, Buddy.state == "accepted"
    )
    return await db.scalar(stmt) is not None


# --- Hội thoại và tin nhắn ---------------------------------------------------


async def member_ids(db: AsyncSession, conv_id: int) -> list[int]:
    """Id mọi thành viên của hội thoại."""
    stmt = select(Member.user_id).where(Member.conv_id == conv_id)
    return list((await db.scalars(stmt)).all())


async def require_member_ids(
    db: AsyncSession, conv_id: int, actor: User
) -> list[int]:
    """Trả danh sách id thành viên; ném ``Forbidden`` nếu ``actor`` không thuộc
    hội thoại (cũng dùng cho hội thoại không tồn tại để không lộ thông tin)."""
    ids = await member_ids(db, conv_id)
    if actor.id not in ids:
        raise Forbidden("Bạn không phải thành viên của hội thoại này.")
    return ids


async def latest_message_id(db: AsyncSession, conv_id: int) -> int:
    """Id tin mới nhất của hội thoại (0 nếu chưa có tin)."""
    stmt = select(func.max(Message.id)).where(Message.conv_id == conv_id)
    return await db.scalar(stmt) or 0


def to_message_out(msg: Message, sender: str | None) -> MessageOut:
    """Dựng ``MessageOut``; ``sender`` là username (None với tin hệ thống)."""
    return MessageOut(
        id=msg.id,
        conv_id=msg.conv_id,
        sender=sender,
        kind=msg.kind,
        text=msg.text,
        created_at=msg.created_at,
        client_msg_id=msg.client_msg_id,
    )


async def store_message(
    db: AsyncSession,
    conv_id: int,
    sender: User | None,
    kind: str,
    text: str,
    client_msg_id: str | None = None,
) -> MessageOut:
    """Ghi một tin vào CSDL (chưa commit) và đánh dấu người gửi đã đọc tới tin đó.

    ``sender=None`` là tin hệ thống.
    """
    msg = Message(
        conv_id=conv_id,
        sender_id=sender.id if sender else None,
        kind=kind,
        text=text,
        client_msg_id=client_msg_id,
    )
    db.add(msg)
    await db.flush()  # có msg.id và created_at
    if sender is not None:
        await db.execute(
            update(Member)
            .where(
                Member.conv_id == conv_id,
                Member.user_id == sender.id,
                Member.last_read_id < msg.id,
            )
            .values(last_read_id=msg.id)
        )
    return to_message_out(msg, sender.username if sender else None)
