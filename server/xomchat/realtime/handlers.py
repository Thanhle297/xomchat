"""Bảng lệnh WebSocket: mỗi lệnh client -> một hàm xử lý gọi service.

Hàm xử lý có dạng ``async def h(ctx, db, user, data) -> dict`` và trả ``ack.data``.
Lỗi nghiệp vụ là ``AppError`` do service ném; ``ws.py`` chuyển thành frame ``error``.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, TypeVar

from pydantic import BaseModel, Field, StrictInt, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import BadRequest
from ..models import User
from ..schemas import MAX_ID
from ..services import ServiceContext, messages, presence
from ..services.common import dump

Handler = Callable[
    [ServiceContext, AsyncSession, User, dict[str, Any]], Awaitable[dict[str, Any]]
]
M = TypeVar("M", bound=BaseModel)
ConvId = Annotated[StrictInt, Field(ge=1, le=MAX_ID)]


class MsgSendData(BaseModel):
    """``data`` của lệnh ``msg.send``."""

    conv_id: ConvId
    text: str
    client_msg_id: str | None = None


class TypingData(BaseModel):
    """``data`` của lệnh ``typing``."""

    conv_id: ConvId
    is_typing: bool = True


class BuzzData(BaseModel):
    """``data`` của lệnh ``buzz``."""

    conv_id: ConvId


class PresenceData(BaseModel):
    """``data`` của lệnh ``presence.set``."""

    status: str
    status_msg: str | None = None


def parse(model: type[M], data: dict[str, Any]) -> M:
    """Kiểm tra ``data`` của lệnh; sai thì ``BadRequest`` nêu tên trường lỗi."""
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        field = ".".join(str(p) for p in exc.errors()[0]["loc"]) or "data"
        raise BadRequest(f"Dữ liệu lệnh không hợp lệ ở '{field}'.") from None


async def handle_ping(
    ctx: ServiceContext, db: AsyncSession, user: User, data: dict[str, Any]
) -> dict[str, Any]:
    """``ping`` -> ``{ts}`` (giây Unix), dùng để đo độ trễ / giữ kết nối."""
    return {"ts": time.time()}


async def handle_msg_send(
    ctx: ServiceContext, db: AsyncSession, user: User, data: dict[str, Any]
) -> dict[str, Any]:
    """``msg.send`` -> lưu, phát ``msg.new``, ack ``{message}``."""
    body = parse(MsgSendData, data)
    out = await messages.send_message(
        ctx, db, user, body.conv_id, body.text, body.client_msg_id
    )
    return {"message": dump(out)}


async def handle_typing(
    ctx: ServiceContext, db: AsyncSession, user: User, data: dict[str, Any]
) -> dict[str, Any]:
    """``typing`` -> báo "đang gõ" cho thành viên khác, ack ``{}``."""
    body = parse(TypingData, data)
    await messages.typing(ctx, db, user, body.conv_id, body.is_typing)
    return {}


async def handle_buzz(
    ctx: ServiceContext, db: AsyncSession, user: User, data: dict[str, Any]
) -> dict[str, Any]:
    """``buzz`` -> rung cửa sổ người kia trong dm (có cooldown), ack ``{}``."""
    body = parse(BuzzData, data)
    await messages.buzz(ctx, db, user, body.conv_id)
    return {}


async def handle_presence_set(
    ctx: ServiceContext, db: AsyncSession, user: User, data: dict[str, Any]
) -> dict[str, Any]:
    """``presence.set`` -> đổi trạng thái, ack ``{user: MeOut}``."""
    body = parse(PresenceData, data)
    out = await presence.set_presence(ctx, db, user, body.status, body.status_msg)
    return {"user": dump(out)}


HANDLERS: dict[str, Handler] = {
    "ping": handle_ping,
    "msg.send": handle_msg_send,
    "typing": handle_typing,
    "buzz": handle_buzz,
    "presence.set": handle_presence_set,
}
