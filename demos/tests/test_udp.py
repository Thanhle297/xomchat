"""Kiểm thử demo chat UDP."""

import io
import random
import socket
import time

import pytest

from demos import udp_chat
from demos.udp_chat import (
    JOIN,
    LEAVE,
    MSG,
    Observation,
    SeqTracker,
    pack,
    start_server_in_background,
    unpack,
)

HOST = "127.0.0.1"


class Peer:
    """Một client thô dùng cho test."""

    def __init__(self, port, nick):
        self.nick = nick
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(2)
        self.sock.connect((HOST, port))
        self.sync()

    def send(self, kind, seq=0, text=""):
        self.sock.send(pack(kind, seq, text))

    def sync(self):
        """Gửi JOIN, trả mọi gói MSG đến trước gói xác nhận."""
        self.send(JOIN, text=self.nick)
        messages = []
        while True:
            kind, seq, text = unpack(self.sock.recv(65535))
            if kind == JOIN:
                return messages
            messages.append((seq, text))


@pytest.fixture
def make_server():
    stops, peers = [], []

    def make(**opts):
        stop, port = start_server_in_background(HOST, 0, **opts)
        stops.append(stop)

        def peer(nick):
            peers.append(Peer(port, nick))
            return peers[-1]

        return port, peer

    yield make
    for p in peers:
        p.sock.close()
    for stop in stops:
        stop()


def exchange(peer, count=40):
    """A gửi ``count`` tin; trả những gì B nhận được."""
    a, b = peer("an"), peer("binh")
    for i in range(1, count + 1):
        a.send(MSG, i, f"tin {i}")
    a.sync()  # server đã xử lý xong mọi tin
    return b.sync()


def test_no_loss_three_clients(make_server):
    _, peer = make_server()
    a, b, c = peer("an"), peer("bình"), peer("chi")
    for i in range(1, 21):
        a.send(MSG, i, f"chào {i} 😀")
    expected = [(i, f"an: chào {i} 😀") for i in range(1, 21)]
    assert a.sync() == []
    assert b.sync() == expected
    assert c.sync() == expected


def test_seeded_loss_is_detected_and_reproducible(make_server):
    runs = []
    for _ in range(2):
        _, peer = make_server(loss=0.3, seed=1)
        runs.append(exchange(peer))
    assert runs[0] == runs[1]
    tracker = SeqTracker()
    lost = sum(tracker.observe(seq).lost for seq, _ in runs[0])
    assert lost > 0
    assert tracker.lost == lost
    assert tracker.received == len(runs[0])
    assert tracker.received + tracker.lost == runs[0][-1][0]


def test_total_loss_still_confirms_join(make_server):
    _, peer = make_server(loss=1.0)
    assert exchange(peer) == []


def test_leave_removes_client(make_server):
    _, peer = make_server()
    a, b = peer("an"), peer("binh")
    b.send(LEAVE)
    a.send(MSG, 1, "còn ai không")
    a.sync()
    # b vào lại là thành viên mới nên không có tin cũ, số đếm bắt đầu lại.
    assert b.sync() == []
    a.send(MSG, 2, "chào lại")
    a.sync()
    assert b.sync() == [(1, "an: chào lại")]


def test_garbage_does_not_crash_server(make_server):
    _, peer = make_server()
    a, b = peer("an"), peer("binh")
    for junk in (b"", b"x", b"\xff" * 9, pack(MSG, 2**32 - 1, "\x1b[2J\xff")):
        a.sock.send(junk)
    a.send(MSG, 1, "vẫn \x1b sống")
    a.sync()
    assert b.sync()[-1][1] == "an: vẫn  sống"


def test_filter_keeps_family_emoji(make_server):
    _, peer = make_server()
    a, b = peer("an"), peer("binh")
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    bidi = "".join(map(chr, [*range(0x202A, 0x202F), *range(0x2066, 0x206A)]))
    a.send(MSG, 1, f"{family}\ta\u00a0b\x1b\x07\x9b{bidi}c")
    a.sync()
    assert b.sync() == [(1, f"an: {family} a bc")]


def test_echo_returns_raw_bytes(make_server):
    port, _ = make_server(echo=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(2)
        for data in (b"", b"\x00\xff rac", bytes(1400)):
            sock.sendto(data, (HOST, port))
            assert sock.recv(65535) == data


def test_seq_tracker_four_cases():
    tracker = SeqTracker()
    assert tracker.observe(1) == Observation("ok")
    assert tracker.observe(4) == Observation("gap", 2)
    assert tracker.observe(2) == Observation("late")
    assert tracker.observe(2) == Observation("dup")
    assert tracker.observe(4) == Observation("dup")
    stats = (tracker.received, tracker.lost, tracker.late, tracker.duplicate)
    assert stats == (3, 1, 1, 2)


def test_stop_twice_and_port_busy():
    stop, port = start_server_in_background(HOST, 0)
    try:
        with pytest.raises(OSError):
            start_server_in_background(HOST, port)
    finally:
        started = time.monotonic()
        stop()
        stop()
    assert time.monotonic() - started < 2
    start_server_in_background(HOST, port)[0]()


def test_seq_tracker_late_after_huge_gap():
    tracker = SeqTracker()
    assert tracker.observe(20002) == Observation("gap", 20001)
    assert tracker.observe(5) == Observation("late")
    assert tracker.observe(5) == Observation("dup")
    assert (tracker.lost, len(tracker.missing)) == (20000, 2)


def test_seq_tracker_forgets_oldest_gap(monkeypatch):
    monkeypatch.setattr(udp_chat, "MAX_GAPS", 2)
    tracker = SeqTracker()
    for seq in (2, 4, 6):  # ba khoảng trống: số 1, 3, 5
        tracker.observe(seq)
    assert tracker.observe(1) == Observation("dup")  # đã bị quên
    assert tracker.observe(3) == Observation("late")
    assert tracker.lost == 2


def test_server_drops_oversized_message(make_server):
    _, peer = make_server()
    a, b = peer("an"), peer("binh")
    a.send(MSG, 1, "x" * 4097)
    a.send(MSG, 2, "x" * 4096)
    a.sync()
    assert b.sync() == [(1, "an: " + "x" * 4096)]


def test_run_client_rejects_oversized_line(make_server, monkeypatch, capsys):
    port, peer = make_server()
    other = peer("binh")
    lines = "a" * 4097 + "\n" + "é" * 2049 + "\nngắn\n"
    monkeypatch.setattr("sys.stdin", io.StringIO(lines))
    seqs = []
    real_send = udp_chat._UdpClient.send

    def spy(client, kind, text="", seq=0):
        if kind == MSG:
            seqs.append(seq)
        real_send(client, kind, text, seq)

    monkeypatch.setattr(udp_chat._UdpClient, "send", spy)
    udp_chat.run_client(HOST, port, nick="an")
    assert capsys.readouterr().out.count("! Tin quá dài") == 2
    assert seqs == [1]  # tin bị bỏ không chiếm số thứ tự
    assert other.sync() == [(1, "an: ngắn")]


def test_run_client_reports_loss(make_server, monkeypatch, capsys):
    port, peer = make_server(loss=0.3, seed=1)
    sender = peer("binh")

    def typing():  # chạy sau khi client đã vào phòng
        for i in range(1, 41):
            sender.send(MSG, i, f"tin {i}")
        sender.sync()
        yield from ()

    # Mô phỏng lại xúc xắc của server: một lần chiều tới, một lần chiều đi.
    rng, assigned, arrived = random.Random(1), 0, []
    for _ in range(40):
        if rng.random() >= 0.3:
            assigned += 1
            if rng.random() >= 0.3:
                arrived.append(assigned)
    monkeypatch.setattr("sys.stdin", typing())
    udp_chat.run_client(HOST, port, nick="an")
    out = capsys.readouterr().out
    lost = arrived[-1] - len(arrived)
    assert lost > 0 and "! Mất " in out
    assert f"Thống kê: nhận {len(arrived)} gói, mất {lost}," in out


@pytest.mark.parametrize("echo", [False, True])
def test_run_client_burst(make_server, monkeypatch, capsys, echo):
    port, peer = make_server(echo=echo)
    other = None if echo else peer("binh")
    monkeypatch.setattr("sys.stdin", io.StringIO("xin chào\n\n"))
    udp_chat.run_client(HOST, port, nick="an", burst=3)
    out = capsys.readouterr().out
    if echo:
        assert "tin số 3/3" in out and "xin chào" in out
        assert "nhận 4 gói, mất 0" in out
    else:
        assert [text for _, text in other.sync()] == [
            "an: tin số 1/3",
            "an: tin số 2/3",
            "an: tin số 3/3",
            "an: xin chào",
        ]


@pytest.mark.parametrize("silent", [False, True])
def test_run_client_without_server(monkeypatch, silent):
    monkeypatch.setattr(udp_chat, "JOIN_WAIT", 0.05)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, 0))
    port = sock.getsockname()[1]
    if not silent:
        sock.close()  # không ai nghe: Linux báo ICMP "port unreachable"
    try:
        with pytest.raises(OSError, match="không trả lời"):
            udp_chat.run_client(HOST, port, nick="an")
    finally:
        sock.close()
