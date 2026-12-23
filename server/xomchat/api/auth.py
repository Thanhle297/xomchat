"""Đăng ký, đăng nhập, đăng xuất."""

from __future__ import annotations

from fastapi import APIRouter, Response

from ..deps import AuthDep, CtxDep, DbDep
from ..schemas import LoginIn, RegisterIn, TokenOut
from ..services import users

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201)
async def register(body: RegisterIn, ctx: CtxDep, db: DbDep) -> TokenOut:
    """Đăng ký tài khoản mới và đăng nhập luôn."""
    return await users.register(ctx, db, body)


@router.post("/login")
async def login(body: LoginIn, ctx: CtxDep, db: DbDep) -> TokenOut:
    """Đăng nhập, nhận token phiên."""
    return await users.login(ctx, db, body)


@router.post("/logout", status_code=204)
async def logout(auth: AuthDep, db: DbDep) -> Response:
    """Xoá phiên của token đang dùng."""
    await users.logout(db, auth.token)
    return Response(status_code=204)
