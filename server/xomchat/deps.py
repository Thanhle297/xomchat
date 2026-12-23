"""Phụ thuộc (dependency) của FastAPI: phiên CSDL, ngữ cảnh service, người dùng.

Đối tượng sống suốt vòng đời ứng dụng (session factory, ``ServiceContext``)
được ``main.lifespan`` đặt vào ``app.state``; ở đây chỉ lấy ra dùng.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.requests import HTTPConnection

from .errors import Unauthorized
from .models import User
from .realtime.manager import ConnectionManager
from .services import ServiceContext, users


def get_session_factory(conn: HTTPConnection) -> async_sessionmaker[AsyncSession]:
    """Nhà máy tạo AsyncSession của ứng dụng."""
    return conn.app.state.session_factory


def get_ctx(conn: HTTPConnection) -> ServiceContext:
    """``ServiceContext`` dùng chung (presence, rate limit, notifier)."""
    return conn.app.state.ctx


def get_manager(conn: HTTPConnection) -> ConnectionManager:
    """Sổ kết nối WebSocket của ứng dụng."""
    return conn.app.state.manager


async def get_db(conn: HTTPConnection) -> AsyncIterator[AsyncSession]:
    """Một AsyncSession cho mỗi request, đóng khi request xong."""
    async with conn.app.state.session_factory() as db:
        yield db


@dataclass
class Auth:
    """Người dùng đã xác thực cùng token đang dùng (để logout xoá đúng phiên)."""

    user: User
    token: str


def parse_bearer(authorization: str | None) -> str:
    """Rút token từ header ``Authorization: Bearer <token>``; sai dạng -> 401."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise Unauthorized()
    return token.strip()


async def get_auth(
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> Auth:
    """Xác thực Bearer token; thiếu/sai/hết hạn -> ``Unauthorized`` (401)."""
    token = parse_bearer(authorization)
    return Auth(user=await users.resolve_token(db, token), token=token)


async def get_current_user(auth: Annotated[Auth, Depends(get_auth)]) -> User:
    """Người dùng hiện tại của request."""
    return auth.user


DbDep = Annotated[AsyncSession, Depends(get_db)]
CtxDep = Annotated[ServiceContext, Depends(get_ctx)]
UserDep = Annotated[User, Depends(get_current_user)]
AuthDep = Annotated[Auth, Depends(get_auth)]
ManagerDep = Annotated[ConnectionManager, Depends(get_manager)]
