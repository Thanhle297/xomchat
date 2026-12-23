"""Trạng thái hiện diện (online/away/busy/invisible) và phát sự kiện presence.

Trạng thái giữ trong bộ nhớ nên chỉ đúng khi chạy 1 tiến trình (hạn chế đã ghi
trong PLAN); hướng mở rộng là Redis.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import TYPE_CHECKING, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import BadRequest
from ..models import Conversation, Member, User
from ..schemas import MeOut, UserStatus
from .common import emit, friend_ids, me_out, release

if TYPE_CHECKING:
    from .context import ServiceContext

SELF_STATUSES = ("online", "away", "busy", "invisible")


class Notifier(Protocol):
    """Cổng đẩy sự kiện tới người dùng. T3 cài đặt bằng ConnectionManager."""

    async def send_to_users(
        self, user_ids: Iterable[int], frame: dict
    ) -> None:
        """Gửi ``frame`` (``{"type", "data"}``) tới mọi kết nối của các user."""
        ...


class PresenceRegistry:
    """Sổ đăng ký hiện diện trong bộ nhớ: đếm kết nối và trạng thái tự đặt."""

    def __init__(self) -> None:
        self._connections: dict[int, int] = defaultdict(int)
        self._status: dict[int, str] = {}  # trạng thái tự đặt, mặc định online

    def connect(self, user_id: int) -> bool:
        """Ghi nhận thêm một kết nối; True nếu đây là kết nối đầu tiên."""
        self._connections[user_id] += 1
        return self._connections[user_id] == 1

    def disconnect(self, user_id: int) -> bool:
        """Ghi nhận mất một kết nối; True nếu đó là kết nối cuối cùng."""
        count = self._connections.get(user_id, 0)
        if count <= 1:
            self._connections.pop(user_id, None)
            return count == 1
        self._connections[user_id] = count - 1
        return False

    def is_connected(self, user_id: int) -> bool:
        """User còn ít nhất một kết nối."""
        return self._connections.get(user_id, 0) > 0

    def set_status(self, user_id: int, status: str) -> None:
        """Đặt trạng thái tự chọn; giữ lại cả khi user mất kết nối."""
        if status not in SELF_STATUSES:
            raise ValueError(f"Trạng thái không hợp lệ: {status!r}")
        self._status[user_id] = status

    def own_status(self, user_id: int) -> str:
        """Trạng thái tự đặt (có thể là ``invisible``), mặc định ``online``."""
        return self._status.get(user_id, "online")

    def is_visible_online(self, user_id: int) -> bool:
        """Đang kết nối và không ẩn mình."""
        return self.is_connected(user_id) and self.own_status(user_id) != "invisible"

    def visible_online_ids(self) -> list[int]:
        """Id mọi user đang online công khai (dùng đếm ``online_count``)."""
        return [u for u in self._connections if self.is_visible_online(u)]

    def effective_status(self, user_id: int, viewer_id: int | None) -> UserStatus:
        """Trạng thái hiển thị với người xem.

        Chưa kết nối -> ``offline``. ``invisible`` -> ``offline``, *kể cả với
        chính user đó* vì ``UserOut.status`` không có giá trị ``invisible``;
        lớp gọi muốn biết lựa chọn thật thì dùng :meth:`own_status`.
        ``viewer_id`` giữ trong chữ ký để mở rộng (vd. cho phép bạn thân thấy).
        """
        if not self.is_connected(user_id):
            return "offline"
        own = self.own_status(user_id)
        return "offline" if own == "invisible" else own  # type: ignore[return-value]


# --- Phát sự kiện ----------------------------------------------------------


async def broadcast_presence(
    ctx: ServiceContext, db: AsyncSession, user: User
) -> None:
    """Phát ``presence.update`` tới bạn bè (``invisible`` phát như ``offline``).

    Trạng thái được đọc *sau* khi truy vấn danh sách bạn (sau ``await``), ngay
    trước khi gửi, để nếu user vừa kết nối lại/đổi trạng thái trong lúc chờ
    thì frame mang giá trị mới nhất, không phải giá trị cũ.
    """
    friends = await friend_ids(db, user.id)
    await release(db)
    data = {
        "username": user.username,
        "status": ctx.presence.effective_status(user.id, None),
        "status_msg": user.status_msg,
    }
    await emit(ctx, friends, "presence.update", data)


async def _broadcast_room_presence(
    ctx: ServiceContext, db: AsyncSession, user: User, joined: bool
) -> None:
    """Phát ``room.presence`` tới thành viên các phòng mà ``user`` đã tham gia."""
    my_rooms = (
        select(Member.conv_id)
        .join(Conversation, Conversation.id == Member.conv_id)
        .where(Member.user_id == user.id, Conversation.kind == "room")
    )
    rows = await db.execute(
        select(Member.conv_id, Member.user_id).where(
            Member.conv_id.in_(my_rooms), Member.user_id != user.id
        )
    )
    by_room: dict[int, list[int]] = defaultdict(list)
    for conv_id, uid in rows.all():
        by_room[conv_id].append(uid)
    await release(db)
    for conv_id, uids in by_room.items():
        data = {"conv_id": conv_id, "username": user.username, "joined": joined}
        await emit(ctx, uids, "room.presence", data)


async def on_user_connected(ctx: ServiceContext, db: AsyncSession, user: User) -> None:
    """Gọi khi user có kết nối *đầu tiên* (sau ``presence.connect``).

    Không phát gì nếu user đang ``invisible``.
    """
    if ctx.presence.own_status(user.id) == "invisible":
        return
    await broadcast_presence(ctx, db, user)
    await _broadcast_room_presence(ctx, db, user, joined=True)


async def on_user_disconnected(
    ctx: ServiceContext, db: AsyncSession, user: User
) -> None:
    """Gọi khi user mất kết nối *cuối cùng* (sau ``presence.disconnect``)."""
    if ctx.presence.own_status(user.id) == "invisible":
        return  # bạn bè vốn đã thấy offline
    await broadcast_presence(ctx, db, user)
    await _broadcast_room_presence(ctx, db, user, joined=False)


async def set_presence(
    ctx: ServiceContext,
    db: AsyncSession,
    actor: User,
    status: str,
    status_msg: str | None = None,
) -> MeOut:
    """Xử lý lệnh ``presence.set``: đổi trạng thái (và câu trạng thái nếu có).

    Phát ``presence.update`` tới bạn bè; nếu việc đổi làm user hiện/ẩn thì phát
    thêm ``room.presence``. Trả ``MeOut`` (có thể là ``invisible``).
    """
    if status not in SELF_STATUSES:
        raise BadRequest("Trạng thái phải là online, away, busy hoặc invisible.")
    if status_msg is not None:
        if len(status_msg) > 100:
            raise BadRequest("Câu trạng thái tối đa 100 ký tự.")
        actor.status_msg = status_msg
        await db.commit()
    was_visible = ctx.presence.is_visible_online(actor.id)
    ctx.presence.set_status(actor.id, status)
    await broadcast_presence(ctx, db, actor)
    now_visible = ctx.presence.is_visible_online(actor.id)
    if was_visible != now_visible:
        await _broadcast_room_presence(ctx, db, actor, joined=now_visible)
    return me_out(ctx, actor)
