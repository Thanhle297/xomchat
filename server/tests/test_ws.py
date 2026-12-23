"""Kiểm thử WebSocket ``/ws`` bằng ``TestClient.websocket_connect``.

Mẹo không bị treo: ``TestClient`` không có timeout khi nhận, nên test dùng
``ws.sync()`` -- gửi ``ping`` rồi đọc tới ack của nó. Các frame trên một socket
đến theo thứ tự, nên mọi sự kiện đã phát *trước* ping đều nằm trong kết quả.
"""

from __future__ import annotations

import itertools
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from helpers import befriend, make_app, open_dm, signup, wait_until
from starlette.websockets import WebSocketDisconnect

_ids = itertools.count(1)
_receiver = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ws-recv")
RECV_TIMEOUT = 10.0  # giây tối đa chờ một frame; quá hạn -> test fail, không treo


@pytest.fixture
def client(tmp_path):
    with TestClient(make_app(tmp_path)) as c:
        yield c


class Sock:
    """Bọc một WebSocket của TestClient, giữ hộp thư các sự kiện đã đọc.

    ``call`` đọc cho tới khi gặp phản hồi của lệnh; mọi sự kiện đọc được trên
    đường đi nằm trong ``inbox`` để test kiểm tra sau bằng :meth:`sync`.
    """

    def __init__(self, ws) -> None:
        self.ws = ws
        self.inbox: list[dict] = []

    def recv(self) -> dict:
        """Nhận một frame JSON có hạn chót ``RECV_TIMEOUT`` (TestClient không có)."""
        future = _receiver.submit(self.ws.receive_json)
        try:
            return future.result(timeout=RECV_TIMEOUT)
        except FutureTimeout:
            raise AssertionError(f"không nhận được frame sau {RECV_TIMEOUT}s") from None

    def send(self, type_: str, **data) -> str:
        """Gửi một lệnh, trả id."""
        frame_id = f"t-{next(_ids)}"
        self.ws.send_json({"type": type_, "id": frame_id, "data": data})
        return frame_id

    def reply(self, frame_id: str) -> dict:
        """Đọc tới ack/error có ``id`` = ``frame_id``."""
        while True:
            frame = self.recv()
            if frame.get("id") == frame_id and frame["type"] in ("ack", "error"):
                return frame
            self.inbox.append(frame)

    def call(self, type_: str, **data) -> dict:
        """Gửi lệnh và trả phản hồi."""
        return self.reply(self.send(type_, **data))

    def sync(self) -> list[dict]:
        """Đồng bộ bằng ping rồi trả (và xoá) mọi sự kiện đã nhận."""
        self.call("ping")
        frames, self.inbox = self.inbox, []
        return frames

    def next_event(self) -> dict:
        """Sự kiện kế tiếp (chờ nếu chưa có)."""
        return self.inbox.pop(0) if self.inbox else self.recv()


@contextmanager
def connect(client: TestClient, user: dict, **query):
    """Mở WebSocket của ``user`` (query bổ sung như ``status=invisible``)."""
    extra = "".join(f"&{k}={v}" for k, v in query.items())
    with client.websocket_connect(f"/ws?token={user['token']}{extra}") as ws:
        yield Sock(ws)


def of_type(frames: list[dict], type_: str) -> list[dict]:
    return [f for f in frames if f["type"] == type_]


def friends(client, *names):
    """Đăng ký các user; mọi cặp là bạn. Trả danh sách user."""
    users = [signup(client, n) for n in names]
    for i, a in enumerate(users):
        for b in users[i + 1:]:
            befriend(client, a, b)
    return users


def test_bad_token_closes_with_4401(client):
    with client.websocket_connect("/ws?token=khong-hop-le") as ws:
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 4401
    with client.websocket_connect("/ws") as ws:  # thiếu token
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 4401


def test_ping_ack_and_unknown_command(client):
    (ann,) = friends(client, "ann")
    with connect(client, ann) as ws:
        ack = ws.call("ping")
        assert ack["type"] == "ack" and isinstance(ack["data"]["ts"], float)
        err = ws.call("khong.co")
        assert err["type"] == "error" and err["code"] == "bad_request"
        assert err["id"] is not None
        invalid = ws.call("msg.send", conv_id="abc", text="x")
        assert invalid["code"] == "bad_request"


def test_dm_message_reaches_both_users_with_ack(client):
    ann, binh = friends(client, "ann", "binh")
    conv_id = open_dm(client, ann, binh)
    with connect(client, ann) as wa, connect(client, binh) as wb:
        wa.sync(), wb.sync()
        ack = wa.call(
            "msg.send", conv_id=conv_id, text="Chào Bình :)", client_msg_id="c-1"
        )
        assert ack["type"] == "ack"
        message = ack["data"]["message"]
        assert message["sender"] == "ann" and message["client_msg_id"] == "c-1"
        got = of_type(wb.sync(), "msg.new")
        assert [f["data"]["message"]["id"] for f in got] == [message["id"]]
        assert got[0]["data"]["message"]["text"] == "Chào Bình :)"
        assert "id" not in got[0]  # sự kiện đẩy không có id
        mine = of_type(wa.sync(), "msg.new")  # người gửi cũng nhận msg.new
        assert [f["data"]["message"]["id"] for f in mine] == [message["id"]]


def test_two_tabs_of_same_user_both_receive(client):
    ann, binh = friends(client, "ann", "binh")
    conv_id = open_dm(client, ann, binh)
    with (
        connect(client, ann) as wa,
        connect(client, binh) as tab1,
        connect(client, binh) as tab2,
    ):
        for ws in (wa, tab1, tab2):
            ws.sync()
        wa.call("msg.send", conv_id=conv_id, text="gửi hai tab")
        for ws in (tab1, tab2):
            got = of_type(ws.sync(), "msg.new")
            assert [f["data"]["message"]["text"] for f in got] == ["gửi hai tab"]


def test_typing_goes_to_other_member_only(client):
    ann, binh = friends(client, "ann", "binh")
    conv_id = open_dm(client, ann, binh)
    with connect(client, ann) as wa, connect(client, binh) as wb:
        wa.sync(), wb.sync()
        assert wa.call("typing", conv_id=conv_id, is_typing=True)["type"] == "ack"
        got = of_type(wb.sync(), "typing")
        expected = {"conv_id": conv_id, "username": "ann", "is_typing": True}
        assert got[0]["data"] == expected
        assert of_type(wa.sync(), "typing") == []


def test_buzz_then_cooldown_is_rate_limited(client):
    ann, binh = friends(client, "ann", "binh")
    conv_id = open_dm(client, ann, binh)
    with connect(client, ann) as wa, connect(client, binh) as wb:
        wa.sync(), wb.sync()
        assert wa.call("buzz", conv_id=conv_id)["type"] == "ack"
        second = wa.call("buzz", conv_id=conv_id)
        assert second["type"] == "error" and second["code"] == "rate_limited"
        buzzes = of_type(wb.sync(), "buzz")
        assert len(buzzes) == 1
        assert buzzes[0]["data"] == {"conv_id": conv_id, "from": "ann"}


def test_presence_online_on_connect_and_offline_only_after_last_tab(client):
    ann, binh = friends(client, "ann", "binh")
    manager = client.app.state.manager
    with connect(client, ann) as wa:
        wa.sync()
        with connect(client, binh) as tab1:
            online = wa.next_event()
            assert online["type"] == "presence.update"
            assert online["data"]["username"] == "binh"
            assert online["data"]["status"] == "online"
            with connect(client, binh) as tab2:
                tab2.sync()
                tab1.ws.close()
                wait_until(lambda: manager.count(2) == 1)  # binh có id 2
                assert of_type(wa.sync(), "presence.update") == []  # còn tab2
            offline = wa.next_event()  # tab cuối đóng
            assert offline["type"] == "presence.update"
            assert offline["data"]["username"] == "binh"
            assert offline["data"]["status"] == "offline"


def test_invisible_login_does_not_broadcast_online(client):
    ann, binh = friends(client, "ann", "binh")
    with connect(client, ann) as wa:
        wa.sync()
        with connect(client, binh, status="invisible") as wb:
            wb.sync()  # server đã xử lý xong việc kết nối
            assert of_type(wa.sync(), "presence.update") == []
            me = client.get("/api/me", headers=binh["headers"]).json()
            assert me["status"] == "invisible"
            listing = client.get("/api/buddies", headers=ann["headers"]).json()
            assert listing["buddies"][0]["status"] == "offline"
            ack = wb.call("presence.set", status="busy", status_msg="họp")
            assert ack["data"]["user"]["status"] == "busy"
            seen = of_type(wa.sync(), "presence.update")
            assert seen[0]["data"]["status"] == "busy"


def test_message_sent_over_rest_is_pushed_over_ws(client):
    ann, binh = friends(client, "ann", "binh")
    conv_id = open_dm(client, ann, binh)
    with connect(client, binh) as wb:
        wb.sync()
        resp = client.post(
            f"/api/conversations/{conv_id}/messages",
            json={"text": "từ REST"},
            headers=ann["headers"],
        )
        assert resp.status_code == 201
        got = of_type(wb.sync(), "msg.new")
        assert got[0]["data"]["message"]["id"] == resp.json()["id"]


def test_broken_json_gets_error_and_connection_stays_alive(client):
    (ann,) = friends(client, "ann")
    with connect(client, ann) as ws:
        raw = ws.ws
        raw.send_text("{không phải json")
        err = raw.receive_json()
        assert err == {
            "type": "error", "id": None, "code": "bad_request",
            "message": "Frame không phải JSON hợp lệ.",
        }
        raw.send_text("[1, 2]")
        assert raw.receive_json()["code"] == "bad_request"
        raw.send_bytes(b"\x00\x01")
        assert raw.receive_json()["code"] == "bad_request"
        assert ws.call("ping")["type"] == "ack"  # vẫn sống


def test_oversized_frame_is_rejected_but_connection_survives(client):
    (ann,) = friends(client, "ann")
    with connect(client, ann) as ws:
        big = '{"type": "ping", "id": "x", "data": {"pad": "%s"}}' % ("a" * 70_000)
        ws.ws.send_text(big)
        assert ws.ws.receive_json()["code"] == "bad_request"
        assert ws.call("ping")["type"] == "ack"


def test_non_member_send_is_forbidden_error_frame(client):
    ann, binh, cuong = friends(client, "ann", "binh", "cuong")
    conv_id = open_dm(client, ann, binh)
    with connect(client, cuong) as ws:
        err = ws.call("msg.send", conv_id=conv_id, text="lén")
        assert err["type"] == "error" and err["code"] == "forbidden"


def test_leaving_group_over_rest_sends_conv_removed_to_all_tabs(client):
    ann, binh = friends(client, "ann", "binh")
    group = client.post(
        "/api/groups", json={"name": "g", "members": ["binh"]}, headers=ann["headers"]
    ).json()
    with connect(client, binh) as tab1, connect(client, binh) as tab2:
        tab1.sync(), tab2.sync()
        url = f"/api/groups/{group['id']}/members/me"
        assert client.delete(url, headers=binh["headers"]).status_code == 204
        for ws in (tab1, tab2):
            removed = of_type(ws.sync(), "conv.removed")
            assert removed[0]["data"] == {"conv_id": group["id"]}


# --- vòng sửa theo review -----------------------------------------------------


def run_in_app(client: TestClient, func, *args):
    """Chạy coroutine ``func(*args)`` trong event loop của app (portal)."""
    return client.portal.call(func, *args)


def my_status(client: TestClient, user: dict) -> str:
    """Trạng thái của chính ``user`` theo ``GET /api/me``."""
    return client.get("/api/me", headers=user["headers"]).json()["status"]


def test_first_connection_resets_status_to_online(client):
    ann, binh = friends(client, "ann", "binh")
    with connect(client, binh, status="invisible") as wb:
        wb.sync()
        assert my_status(client, binh) == "invisible"
    wait_until(lambda: client.app.state.manager.count(2) == 0)
    wait_until(lambda: not client.app.state.ctx.presence.is_connected(2))
    with connect(client, binh) as wb:  # vào lại, không kèm status
        wb.sync()
        me = client.get("/api/me", headers=binh["headers"]).json()
        assert me["status"] == "online"
        listing = client.get("/api/buddies", headers=ann["headers"]).json()
        assert listing["buddies"][0]["status"] == "online"
        wb.call("presence.set", status="busy")
    wait_until(lambda: not client.app.state.ctx.presence.is_connected(2))
    with connect(client, binh) as wb:  # busy không được giữ qua phiên mới
        wb.sync()
        assert my_status(client, binh) == "online"


def test_extra_tab_keeps_current_status(client):
    (ann,) = friends(client, "ann")
    with connect(client, ann) as tab1:
        tab1.call("presence.set", status="busy")
        with connect(client, ann) as tab2:  # tab thứ hai: không reset
            tab2.sync()
            me = client.get("/api/me", headers=ann["headers"]).json()
            assert me["status"] == "busy"


def test_stale_offline_task_is_skipped_when_user_reconnected(client):
    from xomchat.realtime import ws as ws_module

    ann, binh = friends(client, "ann", "binh")
    state = client.app.state
    with connect(client, ann) as wa:
        wa.sync()
        with connect(client, binh) as wb:
            wb.sync()
            wa.sync()
            # Giả lập task "offline" chạy muộn trong khi binh vẫn còn kết nối.
            run_in_app(
                client, ws_module._notify, state.ctx, state.session_factory, 2, False
            )
            assert of_type(wa.sync(), "presence.update") == []


def test_broadcast_reads_latest_status_after_friend_query(client, monkeypatch):
    from xomchat.models import User
    from xomchat.services import presence as presence_service

    ann, binh = friends(client, "ann", "binh")
    state = client.app.state
    real_friend_ids = presence_service.friend_ids

    async def friend_ids_then_reconnect(db, user_id):
        ids = await real_friend_ids(db, user_id)
        state.ctx.presence.connect(user_id)  # user kết nối lại ngay lúc này
        return ids

    async def broadcast():
        async with state.session_factory() as db:
            await presence_service.broadcast_presence(
                state.ctx, db, await db.get(User, 2)
            )

    with connect(client, ann) as wa:
        wa.sync()
        monkeypatch.setattr(presence_service, "friend_ids", friend_ids_then_reconnect)
        run_in_app(client, broadcast)
        frames = of_type(wa.sync(), "presence.update")
        statuses = [f["data"]["status"] for f in frames]
        assert statuses == ["online"]  # không phải "offline" tính từ trước await
        state.ctx.presence.disconnect(2)


def test_quick_reconnect_leaves_friend_seeing_online(client):
    ann, binh = friends(client, "ann", "binh")
    with connect(client, ann) as wa:
        wa.sync()
        with connect(client, binh) as wb:
            wb.sync()
        with connect(client, binh) as wb:  # ngắt rồi nối lại ngay
            wb.sync()
            statuses = []
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                statuses += [
                    f["data"]["status"] for f in of_type(wa.sync(), "presence.update")
                ]
                time.sleep(0.05)
            assert statuses and statuses[-1] == "online"
            listing = client.get("/api/buddies", headers=ann["headers"]).json()
            assert listing["buddies"][0]["status"] == "online"


def test_frame_slightly_over_limit_is_app_error_not_disconnect(client):
    (ann,) = friends(client, "ann")
    limit = client.app.state.settings.max_ws_frame
    with connect(client, ann) as ws:
        pad = "a" * (limit + 500 - 40)
        ws.ws.send_text(f'{{"type":"ping","id":"x","data":{{"p":"{pad}"}}}}')
        assert ws.recv()["code"] == "bad_request"
        assert ws.call("ping")["type"] == "ack"


def test_token_is_redacted_in_uvicorn_log_lines():
    from xomchat.realtime.logfilter import RedactTokenFilter, install

    install()
    install()  # idempotent
    for name in ("uvicorn.error", "uvicorn.access"):
        filters = [f for f in logging.getLogger(name).filters
                   if isinstance(f, RedactTokenFilter)]
        assert len(filters) == 1
    record = logging.LogRecord(
        "uvicorn.error", logging.INFO, __file__, 1,
        '%s - "WebSocket %s" [accepted]',
        ("127.0.0.1:5000", "/ws?token=abc_DEF-123&status=invisible"), None,
    )
    assert RedactTokenFilter().filter(record) is True
    line = record.getMessage()
    assert "abc_DEF-123" not in line
    assert '"WebSocket /ws?token=***&status=invisible"' in line
    plain = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "bình thường %s", ("ok",), None
    )
    RedactTokenFilter().filter(plain)
    assert plain.getMessage() == "bình thường ok"


def test_cli_passes_ws_max_size_to_uvicorn(monkeypatch):
    import uvicorn

    from xomchat import __main__ as cli
    from xomchat.config import Settings

    captured = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: captured.update(kw))
    cli.main(["--port", "9"])
    assert captured["ws_max_size"] == Settings().max_ws_frame + 1024
    assert captured["workers"] == 1
