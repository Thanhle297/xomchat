"""Test hồi quy: đăng xuất đóng WebSocket, giới hạn đăng nhập sai, surrogate lẻ."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from fakes import Env
from fastapi.testclient import TestClient
from helpers import befriend, make_app, open_dm, signup, wait_until

from xomchat.db import create_engine, create_session_factory, init_db
from xomchat.errors import RateLimited, Unauthorized
from xomchat.realtime.manager import encode
from xomchat.schemas import LoginIn, RegisterIn
from xomchat.services import users

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ws-regress")


@pytest.fixture
def client(tmp_path):
    with TestClient(make_app(tmp_path)) as c:
        yield c


def recv(ws) -> dict:
    """Message ASGI kế tiếp, có hạn chót để test không treo."""
    return _pool.submit(ws.receive).result(timeout=5)


def recv_json(ws) -> dict:
    return _pool.submit(ws.receive_json).result(timeout=5)


def close_code(ws) -> int:
    """Bỏ qua các sự kiện, trả mã đóng của server."""
    while (message := recv(ws))["type"] != "websocket.close":
        pass
    return message["code"]


def call(ws, frame_id: str, kind: str, **data) -> dict:
    ws.send_json({"type": kind, "id": frame_id, "data": data})
    while (frame := recv_json(ws)).get("id") != frame_id:
        pass
    return frame


def login(client: TestClient, name: str, password: str = "secret1"):
    body = {"username": name, "password": password}
    return client.post("/api/auth/login", json=body)


def test_logout_closes_only_sockets_of_that_token(client):
    an, binh = signup(client, "annie"), signup(client, "binh")
    befriend(client, an, binh)
    conv = open_dm(client, an, binh)
    other = login(client, "annie").json()["token"]
    with client.websocket_connect(f"/ws?token={an['token']}") as old:
        with client.websocket_connect(f"/ws?token={other}") as kept:
            call(old, "1", "ping")
            call(kept, "2", "ping")
            r = client.post("/api/auth/logout", headers=an["headers"])
            assert r.status_code == 204
            assert close_code(old) == 4401
            # Frame gửi sau khi bị đóng không được xử lý.
            old.send_json(
                {"type": "msg.send", "id": "3",
                 "data": {"conv_id": conv, "text": "lén", "client_msg_id": "x"}}
            )
            # Handler của socket bị đóng thoát ngay: chỉ còn một kết nối.
            presence = client.app.state.ctx.presence
            wait_until(lambda: len(client.app.state.ws_tasks) == 1)
            assert presence.is_connected(1)
            assert client.app.state.manager.total() == 1
            assert call(kept, "4", "ping")["type"] == "ack"
            url = f"/api/conversations/{conv}/messages"
            assert client.get(url, headers=binh["headers"]).json() == []


def test_logout_of_last_connection_broadcasts_offline(client):
    an, binh = signup(client, "annie"), signup(client, "binh")
    befriend(client, an, binh)
    with client.websocket_connect(f"/ws?token={binh['token']}") as friend:
        call(friend, "1", "ping")
        with client.websocket_connect(f"/ws?token={an['token']}") as ws:
            call(ws, "2", "ping")
            client.post("/api/auth/logout", headers=an["headers"])
            assert close_code(ws) == 4401
        statuses = []
        while "offline" not in statuses:
            frame = recv_json(friend)
            if frame["type"] == "presence.update":
                statuses.append(frame["data"]["status"])


def test_logout_between_authentication_and_register(client, monkeypatch):
    an = signup(client, "annie")
    real = users.resolve_token
    calls = []

    async def resolve_then_logout(db, token):
        user = await real(db, token)
        if not calls:
            calls.append(token)
            await users.logout(db, token)
        return user

    monkeypatch.setattr(users, "resolve_token", resolve_then_logout)
    with client.websocket_connect(f"/ws?token={an['token']}") as ws:
        assert close_code(ws) == 4401


def test_login_rest_returns_429_on_sixth_failure(client):
    signup(client, "annie")
    signup(client, "binh")
    codes = [login(client, "annie", "sai-roi").status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    assert login(client, "annie").json()["detail"]["code"] == "rate_limited"
    assert login(client, "binh").status_code == 200  # cùng IP, không khoá theo


async def test_parallel_failures_hash_at_most_five_times(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'race.db'}")
    await init_db(engine)
    factory = create_session_factory(engine)
    async with factory() as db:
        env = Env(db)
        data = RegisterIn(username="annie", password="secret1", display_name="An")
        await users.register(env.ctx, db, data)
    hashed = []

    def fake_verify(*args):
        hashed.append(1)
        return False

    monkeypatch.setattr(users, "verify_password", fake_verify)

    async def attempt():
        async with factory() as db:
            creds = LoginIn(username="annie", password="sai-roi")
            await users.login(env.ctx, db, creds, "1.1.1.1")

    results = await asyncio.gather(
        *(attempt() for _ in range(10)), return_exceptions=True
    )
    await engine.dispose()
    assert len(hashed) == 5
    assert sum(isinstance(r, Unauthorized) for r in results) == 5
    assert sum(isinstance(r, RateLimited) for r in results) == 5


def test_encode_lone_surrogate_is_utf8_and_vietnamese_is_not_escaped():
    encode({"id": "\ud800", "text": "chào"}).encode("utf-8")
    assert "chào" in encode({"text": "chào"})


def test_lone_surrogate_id_keeps_connection(client):
    an = signup(client, "annie")
    with client.websocket_connect(f"/ws?token={an['token']}") as ws:
        ws.send_text('{"type":"ping","id":"\\ud800"}')
        text = _pool.submit(ws.receive_text).result(timeout=5)
        text.encode("utf-8")  # TestClient không tự mã hoá như server thật
        assert '"ack"' in text
        assert call(ws, "2", "ping")["type"] == "ack"
