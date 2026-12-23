"""Đăng ký, đăng nhập, đăng xuất."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from ..deps import AuthDep, CtxDep, DbDep, ManagerDep
from ..schemas import LoginIn, RegisterIn, TokenOut
from ..services import users

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201)
async def register(body: RegisterIn, ctx: CtxDep, db: DbDep) -> TokenOut:
    """Đăng ký tài khoản mới và đăng nhập luôn."""
    return await users.register(ctx, db, body)


@router.post("/login")
async def login(
    body: LoginIn, request: Request, ctx: CtxDep, db: DbDep
) -> TokenOut:
    """Đăng nhập, nhận token phiên."""
    client_ip = request.client.host if request.client else None
    return await users.login(ctx, db, body, client_ip)


@router.post("/logout", status_code=204)
async def logout(auth: AuthDep, db: DbDep, manager: ManagerDep) -> Response:
    """Xoá phiên của token đang dùng và đóng các WebSocket mở bằng token đó."""
    await users.logout(db, auth.token)
    await manager.close_token(auth.token)
    return Response(status_code=204)
