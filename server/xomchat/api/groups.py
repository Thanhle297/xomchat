"""Nhóm riêng: tạo, mời thành viên, rời nhóm."""

from __future__ import annotations

from fastapi import APIRouter, Response

from ..deps import CtxDep, DbDep, UserDep
from ..schemas import ConversationOut, GroupCreateIn, InviteIn
from ..services import conversations
from .conversations import ConvId

router = APIRouter(prefix="/groups", tags=["groups"])


@router.post("", status_code=201)
async def create_group(
    body: GroupCreateIn, user: UserDep, ctx: CtxDep, db: DbDep
) -> ConversationOut:
    """Tạo nhóm và mời các bạn bè vào."""
    return await conversations.create_group(ctx, db, user, body)


@router.post("/{conv_id}/members", status_code=201)
async def invite(
    conv_id: ConvId, body: InviteIn, user: UserDep, ctx: CtxDep, db: DbDep
) -> ConversationOut:
    """Mời một người bạn vào nhóm (chỉ thành viên mới mời được)."""
    return await conversations.invite(ctx, db, user, conv_id, body.username)


@router.delete("/{conv_id}/members/me", status_code=204)
async def leave_group(
    conv_id: ConvId, user: UserDep, ctx: CtxDep, db: DbDep
) -> Response:
    """Rời nhóm."""
    await conversations.leave_group(ctx, db, user, conv_id)
    return Response(status_code=204)
