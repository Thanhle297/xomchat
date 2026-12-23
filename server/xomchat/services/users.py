"""Tài khoản: đăng ký, đăng nhập, phiên (token), hồ sơ và tìm kiếm người dùng."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import BadRequest, Conflict, RateLimited, Unauthorized
from ..models import AuthSession, User, utcnow
from ..schemas import LoginIn, MeOut, ProfilePatch, RegisterIn, TokenOut, UserOut
from ..security import avatar_color, hash_password, new_token, verify_password
from .common import me_out, user_out
from .context import ServiceContext
from .presence import broadcast_presence

SEARCH_LIMIT = 20
_LOGIN_FAILED = "Tên đăng nhập hoặc mật khẩu không đúng."
_LOGIN_BLOCKED = "Bạn đăng nhập sai quá nhiều lần, hãy thử lại sau ít phút."


async def _open_session(ctx: ServiceContext, db: AsyncSession, user: User) -> str:
    """Tạo phiên đăng nhập mới (token ngẫu nhiên, hạn ``token_ttl_days``)."""
    now = utcnow()
    token = new_token()
    expires = now + timedelta(days=ctx.settings.token_ttl_days)
    db.add(
        AuthSession(token=token, user_id=user.id, created_at=now, expires_at=expires)
    )
    await db.commit()
    return token


async def register(ctx: ServiceContext, db: AsyncSession, data: RegisterIn) -> TokenOut:
    """Đăng ký tài khoản mới và đăng nhập luôn.

    Username trùng -> ``Conflict``. Băm scrypt chạy trong luồng riêng để không
    chặn vòng lặp sự kiện.
    """
    if await db.scalar(select(User.id).where(User.username == data.username)):
        raise Conflict("Tên đăng nhập này đã có người dùng.")
    pw_hash, salt = await asyncio.to_thread(hash_password, data.password)
    user = User(
        username=data.username,
        display_name=data.display_name,
        pw_hash=pw_hash,
        salt=salt,
        avatar_color=avatar_color(data.username),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:  # hai yêu cầu đăng ký cùng lúc
        await db.rollback()
        raise Conflict("Tên đăng nhập này đã có người dùng.") from None
    token = await _open_session(ctx, db, user)
    return TokenOut(token=token, user=me_out(ctx, user))


async def login(
    ctx: ServiceContext,
    db: AsyncSession,
    data: LoginIn,
    client_ip: str | None = None,
) -> TokenOut:
    """Đăng nhập; sai tên hay sai mật khẩu đều trả cùng một thông điệp.

    Sai quá nhiều lần (theo ``client_ip``) -> ``RateLimited``.
    """
    username = data.username.lower()
    ip = client_ip or ""
    # Không có await giữa kiểm tra và ghi nhận: yêu cầu song song không lách được.
    attempt = ctx.login_guard.try_acquire(ip, username)
    if attempt is None:
        raise RateLimited(_LOGIN_BLOCKED)
    user = await db.scalar(select(User).where(User.username == username))
    if user is None:
        raise Unauthorized(_LOGIN_FAILED)
    ok = await asyncio.to_thread(
        verify_password, data.password, user.pw_hash, user.salt
    )
    if not ok:
        raise Unauthorized(_LOGIN_FAILED)
    ctx.login_guard.succeed(ip, username, attempt)
    token = await _open_session(ctx, db, user)
    return TokenOut(token=token, user=me_out(ctx, user))


async def logout(db: AsyncSession, token: str) -> None:
    """Xoá phiên của ``token`` (không có thì bỏ qua)."""
    await db.execute(delete(AuthSession).where(AuthSession.token == token))
    await db.commit()


async def resolve_token(db: AsyncSession, token: str | None) -> User:
    """Đổi token thành ``User``.

    Không có / sai -> ``Unauthorized``; hết hạn -> xoá phiên rồi ``Unauthorized``.
    """
    if not token:
        raise Unauthorized()
    session = await db.get(AuthSession, token)
    if session is None:
        raise Unauthorized()
    if session.expires_at <= utcnow():
        await db.delete(session)
        await db.commit()
        raise Unauthorized()
    user = await db.get(User, session.user_id)
    if user is None:
        raise Unauthorized()
    return user


async def update_profile(
    ctx: ServiceContext, db: AsyncSession, actor: User, data: ProfilePatch
) -> UserOut:
    """Sửa tên hiển thị / câu trạng thái. Đổi câu trạng thái thì báo bạn bè."""
    status_changed = (
        data.status_msg is not None and data.status_msg != actor.status_msg
    )
    if data.display_name is not None:
        actor.display_name = data.display_name
    if data.status_msg is not None:
        actor.status_msg = data.status_msg
    await db.commit()
    if status_changed:
        await broadcast_presence(ctx, db, actor)
    return me_out(ctx, actor)


def get_me(ctx: ServiceContext, actor: User) -> MeOut:
    """Thông tin của chính mình (``GET /api/me``), gồm trạng thái ``invisible``."""
    return me_out(ctx, actor)


async def search(
    ctx: ServiceContext, db: AsyncSession, actor: User, q: str
) -> list[UserOut]:
    """Tìm người theo username hoặc tên hiển thị (không phân biệt hoa thường
    với ký tự ASCII), tối đa 20 kết quả, không gồm chính mình."""
    q = q.strip()
    if not q:
        raise BadRequest("Từ khoá tìm kiếm không được để trống.")
    stmt = (
        select(User)
        .where(
            User.id != actor.id,
            or_(
                User.username.icontains(q, autoescape=True),
                User.display_name.icontains(q, autoescape=True),
            ),
        )
        .order_by(User.username)
        .limit(SEARCH_LIMIT)
    )
    users = (await db.scalars(stmt)).all()
    return [user_out(ctx, u, actor.id) for u in users]
