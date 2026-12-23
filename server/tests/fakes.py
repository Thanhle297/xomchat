"""Đồ giả và tiện ích dùng chung cho test tầng services."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from xomchat.config import Settings
from xomchat.models import User
from xomchat.services import ServiceContext, buddies, make_context


class FakeClock:
    """Đồng hồ giả: test tự chỉnh thời gian bằng :meth:`advance`."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeNotifier:
    """Notifier ghi lại mọi sự kiện thành danh sách ``(user_id, frame)``.

    ``hook`` (tuỳ chọn): coroutine ``hook(user_ids, frame)`` chạy mỗi lần gửi,
    để test kiểm tra trạng thái CSDL *tại thời điểm* sự kiện được phát.
    """

    def __init__(self) -> None:
        self.sent: list[tuple[int, dict]] = []
        self.hook: Callable[[list[int], dict], Awaitable[None]] | None = None

    async def send_to_users(self, user_ids: Iterable[int], frame: dict) -> None:
        json.dumps(frame)  # frame bắt buộc JSON-serializable
        user_ids = list(user_ids)
        if self.hook is not None:
            await self.hook(user_ids, frame)
        for uid in user_ids:
            self.sent.append((uid, frame))

    def clear(self) -> None:
        self.sent.clear()

    def frames(self, event_type: str, user_id: int | None = None) -> list[dict]:
        """Các frame loại ``event_type`` (có thể lọc theo người nhận)."""
        return [
            f
            for uid, f in self.sent
            if f["type"] == event_type and user_id in (None, uid)
        ]

    def recipients(self, event_type: str) -> set[int]:
        """Tập người nhận của các frame loại ``event_type``."""
        return {uid for uid, f in self.sent if f["type"] == event_type}

    def types(self) -> list[str]:
        return [f["type"] for _, f in self.sent]


class Env:
    """Bộ dựng cảnh cho test: ctx + notifier + clock giả + phiên DB."""

    def __init__(self, db: AsyncSession, settings: Settings | None = None) -> None:
        self.db = db
        self.clock = FakeClock()
        self.notifier = FakeNotifier()
        self.ctx: ServiceContext = make_context(
            settings or Settings(), self.notifier, clock=self.clock
        )

    async def user(self, username: str, online: bool = False) -> User:
        """Tạo user trực tiếp trong DB (hash giả cho nhanh); tuỳ chọn cho online."""
        user = User(
            username=username,
            display_name=username.title(),
            pw_hash="x",
            salt="x",
        )
        self.db.add(user)
        await self.db.commit()
        if online:
            self.ctx.presence.connect(user.id)
        return user

    async def befriend(self, a: User, b: User) -> None:
        """Kết bạn hai chiều qua service, rồi xoá nhật ký sự kiện."""
        await buddies.request(self.ctx, self.db, a, b.username)
        await buddies.accept(self.ctx, self.db, b, a.username)
        self.notifier.clear()
