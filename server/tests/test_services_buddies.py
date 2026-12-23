"""Kiểm thử services.buddies."""

from __future__ import annotations

import pytest
from fakes import Env
from sqlalchemy import select

from xomchat.errors import BadRequest, Conflict, NotFound
from xomchat.models import DEFAULT_GROUP_NAME, Buddy
from xomchat.services import buddies


@pytest.fixture
def env(session):
    return Env(session)


async def test_request_notifies_target_only(env):
    an, binh = await env.user("an"), await env.user("binh")
    out = await buddies.request(env.ctx, env.db, an, "binh")
    assert [u.username for u in out.outgoing] == ["binh"]
    assert env.notifier.recipients("buddy.request") == {binh.id}
    frame = env.notifier.frames("buddy.request")[0]
    assert frame["data"]["from"]["username"] == "an"
    listing = await buddies.list_buddies(env.ctx, env.db, binh)
    assert listing.incoming[0].username == "an"


async def test_request_rejects_self_duplicate_and_friends(env):
    an, binh = await env.user("an"), await env.user("binh")
    with pytest.raises(BadRequest):
        await buddies.request(env.ctx, env.db, an, "an")
    with pytest.raises(NotFound):
        await buddies.request(env.ctx, env.db, an, "ghost")
    await buddies.request(env.ctx, env.db, an, "binh")
    with pytest.raises(Conflict):
        await buddies.request(env.ctx, env.db, an, "binh")  # đã mời rồi
    await buddies.accept(env.ctx, env.db, binh, "an")
    with pytest.raises(Conflict):
        await buddies.request(env.ctx, env.db, an, "binh")  # đã là bạn


async def test_crossed_requests_become_friends_immediately(env):
    an, binh = await env.user("an"), await env.user("binh")
    await buddies.request(env.ctx, env.db, an, "binh")
    env.notifier.clear()
    out = await buddies.request(env.ctx, env.db, binh, "an")
    assert [b.username for b in out.buddies] == ["an"] and not out.incoming
    assert env.notifier.recipients("buddy.update") == {an.id, binh.id}
    assert env.notifier.frames("buddy.request") == []


async def test_accept_creates_two_accepted_rows_with_default_group(env):
    an, binh = await env.user("an"), await env.user("binh")
    await buddies.request(env.ctx, env.db, an, "binh")
    env.notifier.clear()
    await buddies.accept(env.ctx, env.db, binh, "an")
    rows = (await env.db.scalars(select(Buddy))).all()
    assert len(rows) == 2 and {r.state for r in rows} == {"accepted"}
    assert {r.group_name for r in rows} == {DEFAULT_GROUP_NAME}
    to_an = env.notifier.frames("buddy.update", an.id)[0]["data"]["buddy"]
    assert to_an["username"] == "binh" and to_an["group_name"] == DEFAULT_GROUP_NAME
    assert env.notifier.recipients("buddy.update") == {an.id, binh.id}


async def test_accept_without_invitation_is_not_found(env):
    await env.user("an")
    binh = await env.user("binh")
    with pytest.raises(NotFound):
        await buddies.accept(env.ctx, env.db, binh, "an")


async def test_decline_removes_invitation(env):
    an, binh = await env.user("an"), await env.user("binh")
    await buddies.request(env.ctx, env.db, an, "binh")
    out = await buddies.decline(env.ctx, env.db, binh, "an")
    assert out.incoming == [] and out.buddies == []
    assert (await buddies.list_buddies(env.ctx, env.db, an)).outgoing == []


async def test_remove_notifies_both_sides(env):
    an, binh = await env.user("an"), await env.user("binh")
    await env.befriend(an, binh)
    await buddies.remove(env.ctx, env.db, an, "binh")
    assert env.notifier.frames("buddy.update", an.id)[0]["data"] == {"removed": "binh"}
    assert env.notifier.frames("buddy.update", binh.id)[0]["data"] == {"removed": "an"}
    assert (await buddies.list_buddies(env.ctx, env.db, an)).buddies == []
    with pytest.raises(NotFound):
        await buddies.remove(env.ctx, env.db, an, "binh")
