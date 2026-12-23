"""Phòng cộng đồng: liệt kê, tạo, vào, rời."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from ..deps import CtxDep, DbDep, UserDep
from ..schemas import ConversationOut, RoomCreateIn, RoomJoinOut, RoomOut
from ..services import conversations
from .conversations import ConvId

router = APIRouter(prefix="/rooms", tags=["rooms"])


@router.get("")
async def list_rooms(
    user: UserDep,
    ctx: CtxDep,
    db: DbDep,
    category: Annotated[str | None, Query(max_length=40)] = None,
) -> list[RoomOut]:
    """Danh sách phòng (lọc theo ``category``), kèm số người online."""
    return await conversations.list_rooms(ctx, db, user, category)


@router.post("", status_code=201)
async def create_room(
    body: RoomCreateIn, user: UserDep, ctx: CtxDep, db: DbDep
) -> ConversationOut:
    """Tạo phòng công khai; người tạo tự tham gia."""
    return await conversations.create_room(ctx, db, user, body)


@router.post("/{conv_id}/join")
async def join_room(
    conv_id: ConvId, user: UserDep, ctx: CtxDep, db: DbDep
) -> RoomJoinOut:
    """Vào phòng, nhận hội thoại và danh sách thành viên."""
    return await conversations.join_room(ctx, db, user, conv_id)


@router.post("/{conv_id}/leave", status_code=204)
async def leave_room(
    conv_id: ConvId, user: UserDep, ctx: CtxDep, db: DbDep
) -> Response:
    """Rời phòng."""
    await conversations.leave_room(ctx, db, user, conv_id)
    return Response(status_code=204)
