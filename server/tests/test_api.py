"""Kiểm thử REST API qua ``TestClient`` (chạy cả lifespan, CSDL file tạm)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from helpers import befriend, make_app, open_dm, signup

from xomchat.main import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(make_app(tmp_path)) as c:
        yield c


def error_of(resp) -> dict:
    """Phần ``detail`` chuẩn ``{code, message}`` của một phản hồi lỗi."""
    detail = resp.json()["detail"]
    assert isinstance(detail["code"], str) and isinstance(detail["message"], str)
    return detail


def test_healthz_and_docs(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert "/api/auth/register" in client.get("/openapi.json").json()["paths"]


def test_import_creates_app_without_touching_database():
    # create_app không được mở DB: chưa vào lifespan thì chưa có state.
    app = create_app()
    assert not hasattr(app.state, "engine")


def test_register_login_me_and_logout(client):
    an = signup(client, "ann")
    assert an["user"]["status"] == "online" and an["user"]["username"] == "ann"
    login = client.post(
        "/api/auth/login", json={"username": "ann", "password": "secret1"}
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['token']}"}
    assert client.get("/api/me", headers=headers).json()["display_name"] == "Ann"
    patched = client.patch(
        "/api/me", json={"status_msg": "đang học"}, headers=headers
    )
    assert patched.status_code == 200 and patched.json()["status_msg"] == "đang học"
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/me", headers=headers).status_code == 401
    assert client.get("/api/me", headers=an["headers"]).status_code == 200


def test_missing_or_bad_token_is_401_with_standard_body(client):
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Basic x"}):
        resp = client.get("/api/me", headers=headers)
        assert resp.status_code == 401
        assert error_of(resp)["code"] == "unauthorized"


def test_duplicate_username_is_409_and_wrong_password_401(client):
    signup(client, "ann")
    dup = client.post(
        "/api/auth/register",
        json={"username": "ann", "password": "secret1", "display_name": "An 2"},
    )
    assert dup.status_code == 409 and error_of(dup)["code"] == "conflict"
    bad = client.post("/api/auth/login", json={"username": "ann", "password": "sai"})
    assert bad.status_code == 401 and error_of(bad)["code"] == "unauthorized"


def test_invalid_body_is_422_with_standard_format_and_no_secret_echo(client):
    resp = client.post(
        "/api/auth/register",
        json={"username": "Bad Name", "password": "123", "display_name": "x"},
    )
    assert resp.status_code == 422
    detail = error_of(resp)
    assert detail["code"] == "bad_request"
    locs = {tuple(e["loc"]) for e in detail["errors"]}
    assert ("body", "username") in locs and ("body", "password") in locs
    assert '"input"' not in resp.text  # không phản hồi lại dữ liệu người dùng gửi
    ann = signup(client, "ann")
    assert client.get("/api/users", headers=ann["headers"]).status_code == 422


def test_unknown_route_and_method_use_standard_error(client):
    assert error_of(client.get("/api/khong-co"))["code"] == "not_found"
    assert client.delete("/healthz").status_code == 405


def test_search_users_excludes_self(client):
    an, _ = signup(client, "ann"), signup(client, "annie")
    found = client.get("/api/users", params={"q": "ann"}, headers=an["headers"])
    assert [u["username"] for u in found.json()] == ["annie"]


def test_buddy_flow_over_rest(client):
    an, binh = signup(client, "ann"), signup(client, "binh")
    sent = client.post(
        "/api/buddies/requests", json={"username": "binh"}, headers=an["headers"]
    )
    assert sent.status_code == 201
    assert [u["username"] for u in sent.json()["outgoing"]] == ["binh"]
    incoming = client.get("/api/buddies", headers=binh["headers"]).json()["incoming"]
    assert [u["username"] for u in incoming] == ["ann"]
    again = client.post(
        "/api/buddies/requests", json={"username": "binh"}, headers=an["headers"]
    )
    assert again.status_code == 409
    accepted = client.post("/api/buddies/requests/ann/accept", headers=binh["headers"])
    assert accepted.status_code == 200
    assert [b["username"] for b in accepted.json()["buddies"]] == ["ann"]
    assert accepted.json()["buddies"][0]["group_name"] == "Bạn bè"
    assert client.delete("/api/buddies/binh", headers=an["headers"]).status_code == 204
    assert client.get("/api/buddies", headers=an["headers"]).json()["buddies"] == []
    nothing = client.post("/api/buddies/requests/ann/decline", headers=binh["headers"])
    assert nothing.status_code == 404


def test_dm_send_history_and_read_over_rest(client):
    an, binh = signup(client, "ann"), signup(client, "binh")
    stranger = client.post(
        "/api/conversations/dm", json={"username": "binh"}, headers=an["headers"]
    )
    assert stranger.status_code == 403
    befriend(client, an, binh)
    conv_id = open_dm(client, an, binh)
    assert open_dm(client, binh, an) == conv_id
    ids = []
    for text in ("một", "hai", "ba"):
        r = client.post(
            f"/api/conversations/{conv_id}/messages",
            json={"text": text, "client_msg_id": f"c-{text}"},
            headers=an["headers"],
        )
        assert r.status_code == 201
        assert r.json()["client_msg_id"] == f"c-{text}" and r.json()["sender"] == "ann"
        assert r.json()["created_at"].endswith("Z")
        ids.append(r.json()["id"])
    page = client.get(
        f"/api/conversations/{conv_id}/messages",
        params={"before_id": ids[2], "limit": 2},
        headers=binh["headers"],
    ).json()
    assert [m["text"] for m in page] == ["một", "hai"]
    convs = client.get("/api/conversations", headers=binh["headers"]).json()
    assert convs[0]["unread"] == 3 and convs[0]["name"] == "Ann"
    read = client.post(
        f"/api/conversations/{conv_id}/read",
        json={"last_id": ids[-1]},
        headers=binh["headers"],
    )
    assert read.status_code == 204
    convs = client.get("/api/conversations", headers=binh["headers"]).json()
    assert convs[0]["unread"] == 0
    too_many = client.get(
        f"/api/conversations/{conv_id}/messages", params={"limit": 101},
        headers=an["headers"],
    )
    assert too_many.status_code == 422


def test_non_member_cannot_read_or_send(client):
    an, binh = signup(client, "ann"), signup(client, "binh")
    cuong = signup(client, "cuong")
    befriend(client, an, binh)
    conv_id = open_dm(client, an, binh)
    for resp in (
        client.get(f"/api/conversations/{conv_id}/messages", headers=cuong["headers"]),
        client.post(
            f"/api/conversations/{conv_id}/messages",
            json={"text": "xin chào"},
            headers=cuong["headers"],
        ),
    ):
        assert resp.status_code == 403 and error_of(resp)["code"] == "forbidden"


def test_group_create_invite_and_leave(client):
    an, binh = signup(client, "ann"), signup(client, "binh")
    cuong = signup(client, "cuong")
    befriend(client, an, binh)
    befriend(client, an, cuong)
    made = client.post(
        "/api/groups", json={"name": "Nhóm học", "members": ["binh"]},
        headers=an["headers"],
    )
    assert made.status_code == 201
    group = made.json()
    assert group["kind"] == "group" and set(group["members"]) == {"ann", "binh"}
    invited = client.post(
        f"/api/groups/{group['id']}/members", json={"username": "cuong"},
        headers=an["headers"],
    )
    assert invited.status_code == 201 and "cuong" in invited.json()["members"]
    dup = client.post(
        f"/api/groups/{group['id']}/members", json={"username": "cuong"},
        headers=an["headers"],
    )
    assert dup.status_code == 409
    leave_url = f"/api/groups/{group['id']}/members/me"
    left = client.delete(leave_url, headers=binh["headers"])
    assert left.status_code == 204
    again = client.delete(leave_url, headers=binh["headers"])
    assert again.status_code == 403
    listed = client.get("/api/conversations", headers=binh["headers"]).json()
    assert group["id"] not in [c["id"] for c in listed]


def test_rooms_list_create_join_leave(client):
    an, binh = signup(client, "ann"), signup(client, "binh")
    rooms = client.get("/api/rooms", headers=an["headers"]).json()
    assert len(rooms) == 6
    local = client.get(
        "/api/rooms", params={"category": "Địa phương"}, headers=an["headers"]
    ).json()
    assert len(local) == 2
    made = client.post(
        "/api/rooms",
        json={"name": "Phòng mới", "topic": "thử", "category": "Chung"},
        headers=an["headers"],
    )
    assert made.status_code == 201 and made.json()["kind"] == "room"
    room_id = made.json()["id"]
    joined = client.post(f"/api/rooms/{room_id}/join", headers=binh["headers"])
    assert joined.status_code == 200
    assert {u["username"] for u in joined.json()["members"]} == {"ann", "binh"}
    join_url, leave_url = f"/api/rooms/{room_id}/join", f"/api/rooms/{room_id}/leave"
    assert client.post(join_url, headers=binh["headers"]).status_code == 200
    assert client.post(leave_url, headers=binh["headers"]).status_code == 204
    assert client.post(leave_url, headers=binh["headers"]).status_code == 403
    dup = client.post("/api/rooms", json={"name": "phòng MỚI"}, headers=an["headers"])
    assert dup.status_code == 409
    assert client.post("/api/rooms/9999/join", headers=an["headers"]).status_code == 404


def test_invisible_status_is_visible_only_to_self_on_me(client):
    an = signup(client, "ann")
    app = client.app
    app.state.ctx.presence.set_status(1, "invisible")
    assert client.get("/api/me", headers=an["headers"]).json()["status"] == "invisible"


def test_cors_allows_configured_origin(client):
    resp = client.options(
        "/api/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_static_files_and_spa_fallback(tmp_path):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html>XOMCHAT-SPA</html>", encoding="utf-8")
    (web / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("bí mật", encoding="utf-8")
    app = make_app(tmp_path, static_dir=str(web))
    with TestClient(app) as c:
        assert "XOMCHAT-SPA" in c.get("/").text
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert "XOMCHAT-SPA" in c.get("/phong/12").text  # route phía client
        assert c.get("/healthz").json() == {"status": "ok"}
        api_404 = c.get("/api/khong-co")  # không bị nuốt bởi SPA
        assert api_404.status_code == 404
        assert api_404.json()["detail"]["code"] == "not_found"
        assert c.get("/docs").status_code == 200
        evil_paths = ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../x.txt")
        for evil in evil_paths:
            assert "bí mật" not in c.get(evil).text
