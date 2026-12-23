"""Hội thoại: danh sách, mở dm, lịch sử, gửi tin bằng REST, đánh dấu đã đọc."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Response

from ..deps import CtxDep, DbDep, UserDep
from ..schemas import (
    MAX_ID,
    ConversationOut,
    DmOpenIn,
    MessageIn,
    MessageOut,
    ReadIn,
)
from ..services import conversations, messages

router = APIRouter(prefix="/conversations", tags=["conversations"])

# Id hội thoại trên đường dẫn; ngoài khoảng này SQLite không lưu được -> 422.
ConvId = Annotated[int, Path(ge=1, le=MAX_ID)]


@router.get("")
async def list_conversations(
    user: UserDep, ctx: CtxDep, db: DbDep
) -> list[ConversationOut]:
    """Mọi hội thoại mình tham gia, tin mới nhất lên đầu."""
    return await conversations.list_conversations(ctx, db, user)


@router.post("/dm")
async def open_dm(
    body: DmOpenIn, user: UserDep, ctx: CtxDep, db: DbDep
) -> ConversationOut:
    """Mở (hoặc tạo) hội thoại 1-1 với một người bạn."""
    return await conversations.open_dm(ctx, db, user, body.username)


@router.get("/{conv_id}/messages")
async def history(
    conv_id: ConvId,
    user: UserDep,
    ctx: CtxDep,
    db: DbDep,
    before_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[MessageOut]:
    """Lịch sử tin theo trang, tăng dần theo id."""
    return await messages.history(ctx, db, user, conv_id, before_id, limit)


@router.post("/{conv_id}/messages", status_code=201)
async def send_message(
    conv_id: ConvId, body: MessageIn, user: UserDep, ctx: CtxDep, db: DbDep
) -> MessageOut:
    """Gửi tin bằng REST (thay thế WebSocket); vẫn được đẩy qua WS."""
    return await messages.send_message(
        ctx, db, user, conv_id, body.text, body.client_msg_id
    )


@router.post("/{conv_id}/read", status_code=204)
async def mark_read(
    conv_id: ConvId, body: ReadIn, user: UserDep, ctx: CtxDep, db: DbDep
) -> Response:
    """Đánh dấu đã đọc tới ``last_id``."""
    await messages.mark_read(ctx, db, user, conv_id, body.last_id)
    return Response(status_code=204)
