"""Hồ sơ của chính mình và tìm kiếm người dùng."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from ..deps import CtxDep, DbDep, UserDep
from ..schemas import MeOut, ProfilePatch, UserOut
from ..services import users

router = APIRouter(tags=["users"])


@router.get("/me")
async def get_me(user: UserDep, ctx: CtxDep) -> MeOut:
    """Thông tin của mình (trạng thái thật, có thể là ``invisible``)."""
    return users.get_me(ctx, user)


@router.patch("/me")
async def patch_me(
    body: ProfilePatch, user: UserDep, ctx: CtxDep, db: DbDep
) -> MeOut:
    """Sửa tên hiển thị / câu trạng thái."""
    return await users.update_profile(ctx, db, user, body)


@router.get("/users")
async def search_users(
    q: Annotated[str, Query(min_length=1, max_length=40)],
    user: UserDep,
    ctx: CtxDep,
    db: DbDep,
) -> list[UserOut]:
    """Tìm người theo username hoặc tên hiển thị (tối đa 20 kết quả)."""
    return await users.search(ctx, db, user, q)
