"""Tầng nghiệp vụ (services): độc lập HTTP/WebSocket, đẩy sự kiện qua ``Notifier``.

Quy ước chữ ký: ``async def fn(ctx, db, actor, ...)`` trả về schema ``*Out``;
ghi CSDL và ``commit`` xong mới đẩy sự kiện. Lỗi nghiệp vụ là các lớp trong
``xomchat.errors``.
"""

from . import buddies, common, context, conversations, messages, presence, users
from .context import ServiceContext, make_context
from .presence import Notifier, PresenceRegistry

__all__ = [
    "Notifier",
    "PresenceRegistry",
    "ServiceContext",
    "buddies",
    "common",
    "context",
    "conversations",
    "make_context",
    "messages",
    "presence",
    "users",
]
