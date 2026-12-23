"""Tiện ích cho test API/WebSocket: dựng app với CSDL tạm, đăng ký, kết bạn."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from xomchat.config import Settings
from xomchat.main import create_app


def make_app(tmp_path: Path, **overrides):
    """App dùng file SQLite trong ``tmp_path`` (nhiều kết nối/luồng an toàn)."""
    settings = Settings(db_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    for key, value in overrides.items():
        setattr(settings, key, value)
    return create_app(settings)


def signup(client: TestClient, username: str) -> dict:
    """Đăng ký ``username``; trả ``{"token", "headers", "user", "name"}``."""
    resp = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "password": "secret1",
            "display_name": username.title(),
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return {
        "name": username,
        "token": body["token"],
        "user": body["user"],
        "headers": {"Authorization": f"Bearer {body['token']}"},
    }


def befriend(client: TestClient, a: dict, b: dict) -> None:
    """``a`` mời, ``b`` chấp nhận qua REST."""
    r = client.post(
        "/api/buddies/requests", json={"username": b["name"]}, headers=a["headers"]
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"/api/buddies/requests/{a['name']}/accept", headers=b["headers"]
    )
    assert r.status_code == 200, r.text


def open_dm(client: TestClient, a: dict, b: dict) -> int:
    """Mở dm giữa hai bạn, trả id hội thoại."""
    r = client.post(
        "/api/conversations/dm", json={"username": b["name"]}, headers=a["headers"]
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def wait_until(cond: Callable[[], bool], timeout: float = 3.0) -> None:
    """Chờ ``cond()`` đúng (thăm dò 10 ms); quá hạn thì báo lỗi rõ ràng."""
    deadline = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > deadline:
            raise AssertionError("hết thời gian chờ điều kiện")
        time.sleep(0.01)
