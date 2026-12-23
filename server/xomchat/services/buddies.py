"""Quan hệ bạn bè: mời, chấp nhận, từ chối, huỷ kết bạn, danh sách."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import BadRequest, Conflict, NotFound
from ..models import DEFAULT_GROUP_NAME, Buddy, User
from ..schemas import BuddyListOut, BuddyOut
from .common import dump, emit, require_user, user_out
from .context import ServiceContext


def _buddy_out(
    ctx: ServiceContext, friend: User, row: Buddy, viewer_id: int
) -> BuddyOut:
    """``BuddyOut`` của ``friend`` nhìn từ ``viewer_id`` (kèm nhóm bạn bè)."""
    base = user_out(ctx, friend, viewer_id)
    return BuddyOut(**base.model_dump(), group_name=row.group_name)


async def _get_row(db: AsyncSession, user_id: int, buddy_id: int) -> Buddy | None:
    return await db.get(Buddy, (user_id, buddy_id))


async def _make_friends(
    ctx: ServiceContext, db: AsyncSession, inviter: User, invitee: User
) -> None:
    """Biến lời mời ``inviter -> invitee`` thành quan hệ bạn hai chiều.

    Tạo/cập nhật đúng 2 dòng ``accepted``, commit, rồi báo ``buddy.update`` cho
    cả hai bên.
    """
    for owner, other in ((inviter, invitee), (invitee, inviter)):
        row = await _get_row(db, owner.id, other.id)
        if row is None:
            db.add(Buddy(user_id=owner.id, buddy_id=other.id, state="accepted",
                         group_name=DEFAULT_GROUP_NAME))
        else:
            row.state = "accepted"
    await db.commit()
    for owner, other in ((inviter, invitee), (invitee, inviter)):
        row = await _get_row(db, owner.id, other.id)
        buddy = _buddy_out(ctx, other, row, owner.id)
        await emit(ctx, [owner.id], "buddy.update", {"buddy": dump(buddy)})


async def request(
    ctx: ServiceContext, db: AsyncSession, actor: User, username: str
) -> BuddyListOut:
    """Gửi lời mời kết bạn.

    - Tự mời mình -> ``BadRequest``; đã là bạn hoặc đã mời rồi -> ``Conflict``.
    - Nếu người kia đã mời mình trước (mời chéo) -> thành bạn luôn.
    - Ngược lại người được mời nhận sự kiện ``buddy.request``.
    """
    target = await require_user(db, username)
    if target.id == actor.id:
        raise BadRequest("Bạn không thể tự kết bạn với chính mình.")
    mine = await _get_row(db, actor.id, target.id)
    if mine is not None:
        raise Conflict(
            "Hai bạn đã là bạn bè." if mine.state == "accepted"
            else "Bạn đã gửi lời mời cho người này rồi."
        )
    theirs = await _get_row(db, target.id, actor.id)
    if theirs is not None and theirs.state == "pending":
        await _make_friends(ctx, db, inviter=target, invitee=actor)
    else:
        db.add(Buddy(user_id=actor.id, buddy_id=target.id, state="pending"))
        await db.commit()
        data = {"from": dump(user_out(ctx, actor, target.id))}
        await emit(ctx, [target.id], "buddy.request", data)
    return await list_buddies(ctx, db, actor)


async def accept(
    ctx: ServiceContext, db: AsyncSession, actor: User, username: str
) -> BuddyListOut:
    """Chấp nhận lời mời của ``username``; hai bên nhận ``buddy.update``."""
    inviter = await require_user(db, username)
    row = await _get_row(db, inviter.id, actor.id)
    if row is None or row.state != "pending":
        raise NotFound("Không có lời mời kết bạn từ người này.")
    await _make_friends(ctx, db, inviter=inviter, invitee=actor)
    return await list_buddies(ctx, db, actor)


async def decline(
    ctx: ServiceContext, db: AsyncSession, actor: User, username: str
) -> BuddyListOut:
    """Từ chối lời mời của ``username`` (xoá dòng pending, không báo cho họ)."""
    inviter = await require_user(db, username)
    row = await _get_row(db, inviter.id, actor.id)
    if row is None or row.state != "pending":
        raise NotFound("Không có lời mời kết bạn từ người này.")
    await db.delete(row)
    await db.commit()
    return await list_buddies(ctx, db, actor)


async def remove(
    ctx: ServiceContext, db: AsyncSession, actor: User, username: str
) -> None:
    """Huỷ kết bạn (hoặc thu hồi lời mời đã gửi): xoá quan hệ ở cả hai chiều.

    Hai bên nhận ``buddy.update {removed: <username người còn lại>}``.
    """
    other = await require_user(db, username)
    result = await db.execute(
        delete(Buddy).where(
            ((Buddy.user_id == actor.id) & (Buddy.buddy_id == other.id))
            | ((Buddy.user_id == other.id) & (Buddy.buddy_id == actor.id))
        )
    )
    if result.rowcount == 0:
        raise NotFound("Người này không có trong danh sách bạn bè của bạn.")
    await db.commit()
    await emit(ctx, [actor.id], "buddy.update", {"removed": other.username})
    await emit(ctx, [other.id], "buddy.update", {"removed": actor.username})


async def list_buddies(
    ctx: ServiceContext, db: AsyncSession, actor: User
) -> BuddyListOut:
    """Bạn bè (theo nhóm rồi tên), lời mời đến và lời mời đã gửi của ``actor``."""
    as_owner = (
        select(Buddy, User)
        .join(User, User.id == Buddy.buddy_id)
        .where(Buddy.user_id == actor.id)
        .order_by(Buddy.group_name, User.display_name)
    )
    outgoing, buddies = [], []
    for row, friend in (await db.execute(as_owner)).all():
        if row.state == "accepted":
            buddies.append(_buddy_out(ctx, friend, row, actor.id))
        else:
            outgoing.append(user_out(ctx, friend, actor.id))
    incoming_stmt = (
        select(User)
        .join(Buddy, Buddy.user_id == User.id)
        .where(Buddy.buddy_id == actor.id, Buddy.state == "pending")
        .order_by(Buddy.created_at)
    )
    inviters = (await db.scalars(incoming_stmt)).all()
    incoming = [user_out(ctx, u, actor.id) for u in inviters]
    return BuddyListOut(buddies=buddies, incoming=incoming, outgoing=outgoing)
