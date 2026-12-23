"""Danh sách bạn bè và lời mời kết bạn."""

from __future__ import annotations

from fastapi import APIRouter, Response

from ..deps import CtxDep, DbDep, UserDep
from ..schemas import BuddyListOut, BuddyRequestIn
from ..services import buddies

router = APIRouter(prefix="/buddies", tags=["buddies"])


@router.get("")
async def list_buddies(user: UserDep, ctx: CtxDep, db: DbDep) -> BuddyListOut:
    """Bạn bè, lời mời đến và lời mời đã gửi."""
    return await buddies.list_buddies(ctx, db, user)


@router.post("/requests", status_code=201)
async def send_request(
    body: BuddyRequestIn, user: UserDep, ctx: CtxDep, db: DbDep
) -> BuddyListOut:
    """Gửi lời mời (người kia đã mời mình thì thành bạn luôn)."""
    return await buddies.request(ctx, db, user, body.username)


@router.post("/requests/{username}/accept")
async def accept_request(
    username: str, user: UserDep, ctx: CtxDep, db: DbDep
) -> BuddyListOut:
    """Chấp nhận lời mời của ``username``."""
    return await buddies.accept(ctx, db, user, username)


@router.post("/requests/{username}/decline")
async def decline_request(
    username: str, user: UserDep, ctx: CtxDep, db: DbDep
) -> BuddyListOut:
    """Từ chối lời mời của ``username``."""
    return await buddies.decline(ctx, db, user, username)


@router.delete("/{username}", status_code=204)
async def remove_buddy(
    username: str, user: UserDep, ctx: CtxDep, db: DbDep
) -> Response:
    """Huỷ kết bạn (hoặc thu hồi lời mời đã gửi)."""
    await buddies.remove(ctx, db, user, username)
    return Response(status_code=204)
