"""Kiểm thử đóng khung, socket nghe và luật phòng chat (không cần server)."""

import socket
import struct

import pytest

from demos.chat_room import ChatRoom
from demos.common import (
    MAX_FRAME,
    MAX_LINE,
    LineDecoder,
    LineTooLongError,
    decode_line,
    iter_lines,
    open_listener,
    recv_exact,
    recv_frame,
    send_frame,
)


@pytest.fixture
def pair():
    left, right = socket.socketpair()
    left.settimeout(5)
    right.settimeout(5)
    with left, right:
        yield left, right


def test_recv_exact_joins_pieces_and_detects_close(pair):
    left, right = pair
    left.sendall(b"abc")
    left.sendall(b"def")
    assert recv_exact(right, 5) == b"abcde"
    left.close()
    with pytest.raises(ConnectionError):
        recv_exact(right, 2)


def test_line_decoder_splits_and_joins():
    decoder = LineDecoder()
    data = "chào\r\nbạn\n\nxóm".encode()
    lines = [line for byte in data for line in decoder.feed(bytes([byte]))]
    assert lines == ["chào\r".encode(), "bạn".encode(), b""]
    assert decoder.feed(b"\n") == ["xóm".encode()]


def test_line_decoder_limit():
    exact = b"a" * MAX_LINE
    assert LineDecoder().feed(exact + b"\r\n") == [exact + b"\r"]
    with pytest.raises(LineTooLongError):
        LineDecoder().feed(exact + b"a\n")
    with pytest.raises(LineTooLongError):
        LineDecoder().feed(exact + b"aa")


def test_decode_line_cleans_text():
    assert decode_line(b"a\x1b[31mb\x07\r") == "a[31mb"
    assert decode_line(b"x\xffy") == "x\ufffdy"


def test_good_lines_before_a_long_one_are_kept():
    lines = iter_lines(LineDecoder(), b"mot\nhai\n" + b"a" * 5000 + b"\nba\n")
    assert [next(lines), next(lines)] == [b"mot", b"hai"]
    with pytest.raises(LineTooLongError):
        next(lines)


def test_decode_line_keeps_emoji_and_spaces():
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    assert decode_line(family.encode()) == family
    assert decode_line("a\tb\u00a0c".encode()) == "a b c"
    assert decode_line("x\u202ey\u2066z\x1b\x07".encode()) == "xyz"


def test_frames_round_trip(pair):
    left, right = pair
    send_frame(left, "xin chào\n".encode())
    send_frame(left, b"")
    assert recv_frame(right).decode() == "xin chào\n"
    assert recv_frame(right) == b""


def test_frame_limit(pair):
    left, right = pair
    with pytest.raises(ValueError):
        send_frame(left, bytes(MAX_FRAME + 1))
    left.sendall(struct.pack("!I", MAX_FRAME + 1))
    with pytest.raises(ValueError):
        recv_frame(right)


def test_open_listener_busy_port():
    with open_listener("127.0.0.1", 0) as listener:
        with pytest.raises(OSError):
            open_listener("127.0.0.1", listener.getsockname()[1])


def test_room_join_message_leave():
    room = ChatRoom()
    assert [target for target, _ in room.join(1)] == [1]
    assert (1, "* khach2 đã vào phòng") in room.join(2)
    assert room.handle_line(1, "chào") == [(2, "khach1: chào")]
    assert room.handle_line(1, "   ") == []
    assert room.leave(1) == [(2, "* khach1 đã rời phòng")]
    assert room.leave(1) == []


def test_room_nick_rules():
    room = ChatRoom()
    room.join(1)
    room.join(2)
    assert room.handle_line(1, "/nick Ân_1") == [
        (1, "* khach1 đổi tên thành Ân_1"),
        (2, "* khach1 đổi tên thành Ân_1"),
    ]
    for bad in ["/nick ân_1", "/nick", "/nick a b", "/nick " + "a" * 21, "/abc"]:
        ((target, line),) = room.handle_line(2, bad)
        assert target == 2 and line.startswith("! "), bad


def test_room_guest_name_skips_taken_nick():
    room = ChatRoom()
    room.join(1)
    room.handle_line(1, "/nick KHACH2")
    assert "khach3" in room.join(2)[0][1]


def test_room_list_and_quit():
    room = ChatRoom()
    room.join(1)
    room.join(2)
    assert room.handle_line(1, "/list") == [(1, "* Đang có 2 người: khach1, khach2")]
    assert room.handle_line(1, "/quit") == [
        (1, "* Tạm biệt"),
        (2, "* khach1 đã rời phòng"),
    ]
    assert 1 not in room
    assert room.handle_line(1, "còn đó không") == []
