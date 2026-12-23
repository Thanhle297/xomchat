"""Ngữ cảnh dùng chung cho mọi hàm service.

``ServiceContext`` gom các đối tượng *sống suốt vòng đời tiến trình* (trạng thái
online, bộ giới hạn tốc độ, bộ đẩy sự kiện). Phiên CSDL và người dùng hiện tại
được truyền riêng cho từng lời gọi: ``fn(ctx, db, actor, ...)``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from ..config import Settings
from ..ratelimit import Cooldown, LoginGuard, TokenBucket
from .presence import Notifier, PresenceRegistry


@dataclass
class ServiceContext:
    """Trạng thái và phụ thuộc chung của tầng nghiệp vụ."""

    settings: Settings
    presence: PresenceRegistry
    notifier: Notifier
    # Xô token chống spam tin nhắn, mỗi user một xô (tạo khi gửi tin đầu tiên).
    msg_buckets: dict[int, TokenBucket]
    buzz_cooldown: Cooldown
    login_guard: LoginGuard
    # Đồng hồ đơn điệu; test thay bằng đồng hồ giả.
    clock: Callable[[], float] = time.monotonic


def make_context(
    settings: Settings,
    notifier: Notifier,
    clock: Callable[[], float] = time.monotonic,
) -> ServiceContext:
    """Tạo ``ServiceContext`` với các giới hạn lấy từ ``settings``."""
    return ServiceContext(
        settings=settings,
        presence=PresenceRegistry(),
        notifier=notifier,
        msg_buckets={},
        buzz_cooldown=Cooldown(settings.buzz_cooldown, clock),
        login_guard=LoginGuard(
            settings.login_max_per_user,
            settings.login_max_per_ip,
            settings.login_window,
            clock,
        ),
        clock=clock,
    )
