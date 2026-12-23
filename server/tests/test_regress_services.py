"""Test hồi quy: trùng tên phòng, lời mời song song, giữ pool khi emit, id quá lớn."""

from __future__ import annotations

import asyncio
import unicodedata
from contextlib import asynccontextmanager

import httpx
import pytest
from fakes import Env
from fastapi.testclient import TestClient
from helpers import make_app, signup

from xomchat.db import create_engine, create_session_factory, init_db
from xomchat.schemas import MAX_ID, GroupCreateIn
from xomchat.services import buddies, conversations, messages, presence

HUGE = 10**30
PAIRS = 5  # lặp vài lần để chắc chắn hai yêu cầu chen nhau


# --- Tiện ích ----------------------------------------------------------------


@asynccontextmanager
async def async_client(tmp_path):
    """Client bất đồng bộ trên app dùng CSDL file (mỗi request một kết nối)."""
    app = make_app(tmp_path)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            yield c


async def register(client: httpx.AsyncClient, name: str) -> dict[str, str]:
    """Đăng ký ``name``, trả header xác thực."""
    body = {"username": name, "password": "secret1", "display_name": name}
    resp = await client.post("/api/auth/register", json=body)
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture
def client(tmp_path):
    with TestClient(make_app(tmp_path)) as c:
        yield c


# --- Lỗi 3: trùng tên phòng ----------------------------------------------------


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (None, "ÔN THI CAO HỌC"),  # trùng phòng có sẵn
        (None, unicodedata.normalize("NFD", "Ôn thi cao học")),
        ("ĐÀ NẴNG", "đà nẵng"),
    ],
)
def test_room_name_is_unique_ignoring_vietnamese_case(client, first, second):
    headers = signup(client, "ann")["headers"]
    if first:
        made = client.post("/api/rooms", json={"name": first}, headers=headers)
        assert made.status_code == 201, made.text
    resp = client.post("/api/rooms", json={"name": second}, headers=headers)
    assert resp.status_code == 409, resp.text


async def test_parallel_room_creation_only_one_wins(tmp_path):
    async with async_client(tmp_path) as client:
        heads = [await register(client, n) for n in ("ann", "binh")]
        for i in range(PAIRS):
            names = (f"Đà Lạt {i}", f"ĐÀ LẠT {i}")
            resps = await asyncio.gather(
                *(
                    client.post("/api/rooms", json={"name": n}, headers=h)
                    for n, h in zip(names, heads, strict=True)
                )
            )
            assert sorted(r.status_code for r in resps) == [201, 409]
        rooms = (await client.get("/api/rooms", headers=heads[0])).json()
        assert sum(r["name"].casefold().startswith("đà lạt") for r in rooms) == PAIRS


# --- Lỗi 4, 5: lời mời song song -------------------------------------------------


async def test_parallel_same_request_is_201_and_409(tmp_path):
    async with async_client(tmp_path) as client:
        for i in range(PAIRS):
            a = await register(client, f"a{i}_x")
            await register(client, f"b{i}_x")
            url, body = "/api/buddies/requests", {"username": f"b{i}_x"}
            resps = await asyncio.gather(
                *(client.post(url, json=body, headers=a) for _ in range(2))
            )
            assert sorted(r.status_code for r in resps) == [201, 409]


async def test_parallel_mutual_requests_become_friends(tmp_path):
    async with async_client(tmp_path) as client:
        for i in range(PAIRS):
            names = (f"a{i}_x", f"b{i}_x")
            a, b = [await register(client, n) for n in names]
            resps = await asyncio.gather(
                client.post(
                    "/api/buddies/requests", json={"username": names[1]}, headers=a
                ),
                client.post(
                    "/api/buddies/requests", json={"username": names[0]}, headers=b
                ),
            )
            assert [r.status_code for r in resps] == [201, 201]
            for head, other in ((a, names[1]), (b, names[0])):
                got = (await client.get("/api/buddies", headers=head)).json()
                assert [u["username"] for u in got["buddies"]] == [other]
                assert got["incoming"] == [] and got["outgoing"] == []


# --- Lỗi 6: không giữ kết nối khi emit ---------------------------------------------


@pytest.fixture
async def pooled(tmp_path):
    """``Env`` trên CSDL file, ghi lại số kết nối đang bị giữ ở mỗi lần emit."""
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'pool.db'}")
    await init_db(engine)
    async with create_session_factory(engine)() as db:
        env = Env(db)
        held: list[tuple[str, int]] = []

        async def hook(user_ids, frame):
            held.append((frame["type"], engine.pool.checkedout()))

        env.notifier.hook = hook
        yield env, held
    await engine.dispose()


def assert_released(held, *expected_types):
    """Mọi sự kiện mong đợi đã phát, và không lần nào còn giữ kết nối."""
    assert set(expected_types) <= {t for t, _ in held}
    assert [item for item in held if item[1]] == []
    held.clear()


async def make_friends(env):
    an, binh = [await env.user(n, online=True) for n in ("an", "binh")]
    await env.befriend(an, binh)
    return an, binh


async def test_buddy_and_dm_events_release_pool(pooled):
    env, held = pooled
    an, binh = await env.user("an"), await env.user("binh")
    await buddies.request(env.ctx, env.db, an, "binh")
    assert_released(held, "buddy.request")
    await buddies.accept(env.ctx, env.db, binh, "an")
    assert_released(held, "buddy.update")
    dm = await conversations.open_dm(env.ctx, env.db, an, "binh")
    assert_released(held, "conv.update")
    await messages.typing(env.ctx, env.db, an, dm.id, True)
    assert_released(held, "typing")


async def test_presence_events_release_pool(pooled):
    env, held = pooled
    an, binh = await make_friends(env)
    room = (await conversations.list_rooms(env.ctx, env.db, an))[0].id
    await conversations.join_room(env.ctx, env.db, an, room)
    await conversations.join_room(env.ctx, env.db, binh, room)
    held.clear()
    await presence.on_user_connected(env.ctx, env.db, an)
    assert_released(held, "presence.update", "room.presence")
    await presence.set_presence(env.ctx, env.db, an, "invisible")
    assert_released(held, "presence.update", "room.presence")


async def test_group_events_release_pool(pooled):
    env, held = pooled
    an, binh = await make_friends(env)
    cuong = await env.user("cuong")
    await env.befriend(an, cuong)
    held.clear()
    data = GroupCreateIn(name="Nhóm", members=["binh"])
    group = await conversations.create_group(env.ctx, env.db, an, data)
    assert_released(held, "conv.update", "msg.new")
    await conversations.invite(env.ctx, env.db, an, group.id, "cuong")
    assert_released(held, "conv.update", "msg.new")
    await conversations.leave_group(env.ctx, env.db, an, group.id)
    assert_released(held, "conv.removed", "conv.update", "msg.new")


async def test_room_events_release_pool(pooled):
    env, held = pooled
    an, binh = await make_friends(env)
    room = (await conversations.list_rooms(env.ctx, env.db, an))[0].id
    await conversations.join_room(env.ctx, env.db, an, room)
    held.clear()
    await conversations.join_room(env.ctx, env.db, binh, room)
    assert_released(held, "conv.update", "room.presence", "msg.new")
    await conversations.leave_room(env.ctx, env.db, binh, room)
    assert_released(held, "conv.removed", "room.presence", "msg.new")


# --- Lỗi 7: id vượt 64 bit -----------------------------------------------------

REST_CALLS = [
    ("GET", "/api/conversations/{}/messages", None),
    ("POST", "/api/conversations/{}/messages", {"text": "chào"}),
    ("POST", "/api/conversations/{}/read", {"last_id": 1}),
    ("POST", "/api/groups/{}/members", {"username": "ann"}),
    ("DELETE", "/api/groups/{}/members/me", None),
    ("POST", "/api/rooms/{}/join", None),
    ("POST", "/api/rooms/{}/leave", None),
]


@pytest.mark.parametrize(("method", "path", "body"), REST_CALLS)
def test_rest_rejects_out_of_range_conv_id(client, method, path, body):
    headers = signup(client, "ann")["headers"]
    for bad in (HUGE, MAX_ID + 1, 0):
        resp = client.request(method, path.format(bad), json=body, headers=headers)
        assert resp.status_code == 422, resp.text
    ok = client.request(method, path.format(MAX_ID), json=body, headers=headers)
    assert ok.status_code in (403, 404), ok.text


def test_rest_rejects_out_of_range_before_id(client):
    headers = signup(client, "ann")["headers"]
    url = "/api/conversations/1/messages?before_id={}"
    assert client.get(url.format(HUGE), headers=headers).status_code == 422
    assert client.get(url.format(MAX_ID), headers=headers).status_code == 403


@pytest.mark.parametrize(
    ("command", "extra"),
    [("msg.send", {"text": "chào"}), ("typing", {}), ("buzz", {})],
)
def test_ws_rejects_out_of_range_conv_id(client, command, extra):
    token = signup(client, "ann")["token"]
    with client.websocket_connect(f"/ws?token={token}") as ws:
        for conv_id, code in ((HUGE, "bad_request"), (MAX_ID, "forbidden")):
            data = {"conv_id": conv_id, **extra}
            ws.send_json({"type": command, "id": "1", "data": data})
            frame = ws.receive_json()
            while frame["type"] not in ("ack", "error"):
                frame = ws.receive_json()
            assert frame["type"] == "error" and frame["code"] == code, frame
