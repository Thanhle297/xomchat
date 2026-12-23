"""Kiểm thử services.users: đăng ký, đăng nhập, phiên, hồ sơ, tìm kiếm."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fakes import Env
from sqlalchemy import select

from xomchat.errors import BadRequest, Conflict, RateLimited, Unauthorized
from xomchat.models import AuthSession, utcnow
from xomchat.schemas import LoginIn, ProfilePatch, RegisterIn
from xomchat.security import hash_password, verify_password
from xomchat.services import users


@pytest.fixture
def env(session):
    return Env(session)


def reg(name="annie", password="secret1"):
    return RegisterIn(username=name, password=password, display_name=name.title())


async def test_register_returns_token_and_user(env):
    out = await users.register(env.ctx, env.db, reg("annie"))
    assert out.user.username == "annie" and out.user.status == "online"
    user = await users.resolve_token(env.db, out.token)
    assert user.username == "annie"


async def test_register_duplicate_username_conflicts(env):
    await users.register(env.ctx, env.db, reg("annie"))
    with pytest.raises(Conflict):
        await users.register(env.ctx, env.db, reg("annie", "other-pass"))


def test_hash_password_survives_lone_surrogate():
    pw_hash, salt = hash_password("ab\ud800cdef")
    assert verify_password("ab\ud800cdef", pw_hash, salt)


async def test_login_success_and_wrong_password_same_message_as_unknown_user(env):
    await users.register(env.ctx, env.db, reg("annie", "secret1"))
    creds = LoginIn(username="annie", password="secret1")
    ok = await users.login(env.ctx, env.db, creds)
    assert ok.user.username == "annie"
    with pytest.raises(Unauthorized) as bad_pw:
        await users.login(env.ctx, env.db, LoginIn(username="annie", password="nope"))
    with pytest.raises(Unauthorized) as bad_user:
        await users.login(env.ctx, env.db, LoginIn(username="ghost", password="nope"))
    assert bad_pw.value.message == bad_user.value.message


async def test_resolve_token_rejects_missing_and_unknown(env):
    for token in (None, "", "khong-co"):
        with pytest.raises(Unauthorized):
            await users.resolve_token(env.db, token)


async def test_expired_session_is_rejected_and_deleted(env):
    out = await users.register(env.ctx, env.db, reg("annie"))
    session = await env.db.get(AuthSession, out.token)
    session.expires_at = utcnow() - timedelta(seconds=1)
    await env.db.commit()
    with pytest.raises(Unauthorized):
        await users.resolve_token(env.db, out.token)
    assert await env.db.scalar(select(AuthSession)) is None


async def test_logout_invalidates_token(env):
    out = await users.register(env.ctx, env.db, reg("annie"))
    await users.logout(env.db, out.token)
    with pytest.raises(Unauthorized):
        await users.resolve_token(env.db, out.token)


async def test_update_profile_status_msg_notifies_friends_only(env):
    an, binh, cuong = [await env.user(n) for n in ("an", "binh", "cuong")]
    await env.befriend(an, binh)
    out = await users.update_profile(
        env.ctx, env.db, an, ProfilePatch(status_msg="đang học bài")
    )
    assert out.status_msg == "đang học bài"
    frames = env.notifier.frames("presence.update")
    assert env.notifier.recipients("presence.update") == {binh.id}
    assert frames[0]["data"] == {
        "username": "an", "status": "offline", "status_msg": "đang học bài"
    }
    assert cuong.id not in env.notifier.recipients("presence.update")


async def test_update_profile_display_name_does_not_broadcast(env):
    an = await env.user("an")
    out = await users.update_profile(
        env.ctx, env.db, an, ProfilePatch(display_name="An Nguyễn")
    )
    assert out.display_name == "An Nguyễn"
    assert env.notifier.sent == []


async def test_search_excludes_self_matches_name_and_shows_status(env):
    an = await env.user("an")
    binh = await env.user("binh", online=True)
    await env.user("anh_tuan")
    res = await users.search(env.ctx, env.db, an, "AN")
    assert [u.username for u in res] == ["anh_tuan"]  # không có chính "an"
    res = await users.search(env.ctx, env.db, an, "bin")
    assert res[0].username == "binh" and res[0].status == "online"
    assert binh.id  # có kết nối nên online


async def test_search_limit_20_and_blank_rejected(env):
    me = await env.user("me")
    for i in range(25):
        await env.user(f"user{i:02d}")
    assert len(await users.search(env.ctx, env.db, me, "user")) == 20
    with pytest.raises(BadRequest):
        await users.search(env.ctx, env.db, me, "   ")


async def test_me_out_shows_invisible_to_self_but_not_to_others(env):
    an, binh = await env.user("an", online=True), await env.user("binh", online=True)
    await env.befriend(an, binh)
    env.ctx.presence.set_status(an.id, "invisible")
    assert users.get_me(env.ctx, an).status == "invisible"
    patched = await users.update_profile(
        env.ctx, env.db, an, ProfilePatch(display_name="An Mới")
    )
    assert patched.status == "invisible"
    listed = await users.search(env.ctx, env.db, binh, "an")
    assert listed[0].status == "offline"


async def test_login_returns_own_chosen_status(env):
    out = await users.register(env.ctx, env.db, reg("annie"))
    user = await users.resolve_token(env.db, out.token)
    env.ctx.presence.set_status(user.id, "busy")
    again = await users.login(
        env.ctx, env.db, LoginIn(username="annie", password="secret1")
    )
    assert again.user.status == "busy"


async def _fail(env, name, ip="1.1.1.1"):
    creds = LoginIn(username=name, password="sai-roi")
    await users.login(env.ctx, env.db, creds, ip)


async def test_login_blocks_after_five_failures_until_window_passes(env):
    await users.register(env.ctx, env.db, reg("annie"))
    good = LoginIn(username="annie", password="secret1")
    for name in ("annie", "ANNIE", "Annie", "annie", "annie"):
        with pytest.raises(Unauthorized):
            await _fail(env, name)
    with pytest.raises(RateLimited):
        await users.login(env.ctx, env.db, good, "1.1.1.1")
    # IP khác vẫn vào được: kẻ lạ không khoá được tài khoản người khác.
    assert await users.login(env.ctx, env.db, good, "2.2.2.2")
    env.clock.advance(301)
    assert await users.login(env.ctx, env.db, good, "1.1.1.1")


async def test_login_success_resets_pair_counter(env):
    await users.register(env.ctx, env.db, reg("annie"))
    good = LoginIn(username="annie", password="secret1")
    for _ in range(3):
        for _ in range(4):
            with pytest.raises(Unauthorized):
                await _fail(env, "annie")
        assert await users.login(env.ctx, env.db, good, "1.1.1.1")


async def test_login_limits_unknown_usernames_per_ip(env):
    for i in range(30):
        with pytest.raises(Unauthorized):
            await _fail(env, f"ghost{i}")
    with pytest.raises(RateLimited):
        await _fail(env, "ghost99")
