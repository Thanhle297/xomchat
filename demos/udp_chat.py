"""Chat qua UDP: tự làm lấy những gì TCP vốn làm sẵn.

Nguyên lý: UDP gửi từng datagram rời nhau, không có kết nối, không bảo đảm tới
nơi, không bảo đảm đúng thứ tự. Mỗi gói ở đây gồm header ``!BI`` (1 byte loại,
4 byte số thứ tự) rồi tới nội dung UTF-8. Server nhớ địa chỉ của từng client và
đánh số riêng cho từng người nhận; nhờ số thứ tự, client biết gói bị mất, đến
muộn hay trùng (``SeqTracker``).

Số thứ tự người nhận thấy là do server gán, nên họ chỉ phát hiện được mất gói ở
chiều server -> client. Gói mất ở chiều client -> server xảy ra trước khi gán
số: chỉ server biết (ghi log), người nhận không thấy khoảng trống. Vì ``loss``
áp ở cả hai chiều, một tin tới được người nhận với xác suất (1 - loss)^2. Ví dụ
loss 0.3 thì mất thật khoảng 51% nhưng người nhận chỉ thấy khoảng 30%.

Ưu điểm: giữ nguyên ranh giới thông điệp (không cần đóng khung), nhẹ, một socket
phục vụ mọi client, không phải chờ gói cũ gửi lại.
Nhược điểm: ứng dụng phải tự lo mất gói và thứ tự. Ở đây chỉ *phát hiện*, không
gửi lại (trừ JOIN). Gói cuối cùng bị mất thì không phát hiện được vì không có
gói sau làm lộ khoảng trống.

UDP không có khái niệm ngắt kết nối nên chỉ gói LEAVE mới gỡ được client;
client bị tắt đột ngột vẫn nằm trong danh sách tới khi server dừng.

Tham số ``loss`` mô phỏng mạng mất gói (chỉ áp cho MSG, cả chiều nhận lẫn chiều
gửi). Nội dung một tin dài tối đa 4096 byte UTF-8, như phần TCP.

``echo=True`` chỉ dành cho đo đạc (T7): trả nguyên datagram, vẫn áp ``loss`` cho
mọi gói kể cả JOIN. Không dùng chế độ này với ``udp client``.
"""

from __future__ import annotations

import logging
import random
import socket
import struct
import sys
import threading
import time
from collections.abc import Callable
from typing import NamedTuple

HEADER = struct.Struct("!BI")
JOIN, MSG, LEAVE = 1, 2, 3
MAX_DATAGRAM = 65535
MAX_NICK = 20
MAX_TEXT = 4096  # byte UTF-8 của một tin, giống giới hạn dòng của phần TCP
# Số khoảng trống nhiều nhất được nhớ để nhận ra gói đến muộn.
MAX_GAPS = 1000
JOIN_ATTEMPTS = 4
JOIN_WAIT = 0.5

log = logging.getLogger("demos")


def pack(kind: int, seq: int, text: str = "") -> bytes:
    """Tạo một gói: header rồi nội dung UTF-8."""
    return HEADER.pack(kind, seq) + text.encode("utf-8", errors="replace")


def unpack(data: bytes) -> tuple[int, int, str] | None:
    """Tách gói thành (loại, số thứ tự, nội dung); gói hỏng hoặc lạ trả None."""
    if len(data) < HEADER.size:
        return None
    kind, seq = HEADER.unpack_from(data)
    if kind not in (JOIN, MSG, LEAVE):
        return None
    text = data[HEADER.size :].decode("utf-8", errors="replace")
    return kind, seq, _clean(text)


def _clean(text: str) -> str:
    """Bỏ mã điều khiển (ESC...) và ký tự đổi chiều chữ để không ai phá terminal.

    Tab và dấu cách không ngắt thành dấu cách thường; giữ ZWJ (U+200D) vì nó
    ghép các emoji như gia đình.
    """
    text = text.replace("\t", " ").replace("\u00a0", " ")
    return "".join(c for c in text if c.isprintable() or c == "\u200d")


class Observation(NamedTuple):
    """Kết quả xét một số thứ tự: ``status`` là ok, gap, late hoặc dup."""

    status: str
    lost: int = 0


class SeqTracker:
    """Theo dõi số thứ tự nhận được (bắt đầu từ ``first``) và thống kê.

    ``missing`` nhớ các khoảng số còn thiếu dưới dạng ``range`` nên khoảng trống
    lớn cỡ nào cũng tốn như nhau. Quá ``MAX_GAPS`` khoảng thì quên khoảng cũ
    nhất: gói thuộc khoảng đó nếu đến sau sẽ bị tính là trùng và vẫn tính mất.
    """

    def __init__(self, first: int = 1) -> None:
        self.next = first
        self.missing: list[range] = []
        self.received = self.lost = self.late = self.duplicate = 0

    def observe(self, seq: int) -> Observation:
        """Ghi nhận một gói có số thứ tự ``seq``."""
        if seq >= self.next:
            gap = seq - self.next
            if gap:
                self.missing.append(range(self.next, seq))
                del self.missing[:-MAX_GAPS]
            self.next = seq + 1
            self.received += 1
            self.lost += gap
            return Observation("gap" if gap else "ok", gap)
        if self._fill(seq):
            # Gói tưởng đã mất hoá ra chỉ đến muộn.
            self.received += 1
            self.late += 1
            self.lost -= 1
            return Observation("late")
        self.duplicate += 1
        return Observation("dup")

    def _fill(self, seq: int) -> bool:
        """Bỏ ``seq`` khỏi các khoảng còn thiếu; không có thì trả False."""
        for i, gap in enumerate(self.missing):
            if seq in gap:
                parts = (range(gap.start, seq), range(seq + 1, gap.stop))
                self.missing[i : i + 1] = [part for part in parts if part]
                del self.missing[:-MAX_GAPS]
                return True
        return False

    def summary(self) -> str:
        """Một dòng thống kê để in lúc thoát."""
        return (
            f"Thống kê: nhận {self.received} gói, mất {self.lost}, "
            f"đến muộn {self.late}, trùng {self.duplicate}"
        )


class _Member:
    """Những gì server nhớ về một client."""

    def __init__(self, nick: str) -> None:
        self.nick = nick
        self.sent = 0  # số thứ tự gần nhất đã gán cho gói gửi TỚI client này
        self.inbound = SeqTracker()  # theo dõi gói đến TỪ client này


class _UdpServer:
    """Vòng lặp một luồng: một socket phục vụ mọi client."""

    def __init__(self, sock: socket.socket, loss: float, seed, echo: bool) -> None:
        self.sock = sock
        self.loss = loss
        self.echo = echo
        self.rng = random.Random(seed)
        self.members: dict[tuple, _Member] = {}
        self.stopping = threading.Event()

    def serve(self) -> None:
        self.sock.settimeout(0.1)
        while not self.stopping.is_set():
            try:
                data, addr = self.sock.recvfrom(MAX_DATAGRAM)
            except (TimeoutError, ConnectionResetError):
                # Windows báo ConnectionResetError khi client trước đó đã tắt.
                continue
            except OSError as exc:
                log.warning("udp: lỗi nhận: %s", exc)
                continue
            self.handle(data, addr)

    def drop(self) -> bool:
        """Tung xúc xắc xem gói này có bị "mạng" làm mất không."""
        return self.loss > 0 and self.rng.random() < self.loss

    def send(self, data: bytes, addr: tuple) -> None:
        try:
            self.sock.sendto(data, addr)
        except OSError as exc:
            log.info("udp: không gửi được tới %s: %s", addr, exc)

    def handle(self, data: bytes, addr: tuple) -> None:
        if self.echo:
            if not self.drop() and not self.drop():
                self.send(data, addr)
            return
        packet = unpack(data)
        if packet is None:
            log.info("udp: bỏ qua gói lạ từ %s", addr)
            return
        kind, seq, text = packet
        if kind == JOIN:
            self.join(addr, text)
        elif kind == LEAVE:
            if member := self.members.pop(addr, None):
                log.info("udp: %s rời phòng", member.nick)
        elif addr in self.members:
            if len(data) - HEADER.size > MAX_TEXT:
                log.info("udp: bỏ tin quá dài từ %s", self.members[addr].nick)
            elif not self.drop():
                self.relay(addr, seq, text)

    def join(self, addr: tuple, nick: str) -> None:
        """Ghi nhớ client và gửi xác nhận (không áp ``loss``)."""
        member = self.members.get(addr)
        if member is None:
            nick = nick.strip()[:MAX_NICK] or f"khach{len(self.members) + 1}"
            member = self.members[addr] = _Member(nick)
            log.info("udp: %s vào phòng từ %s", member.nick, addr)
        self.send(pack(JOIN, member.sent, member.nick), addr)

    def relay(self, sender: tuple, seq: int, text: str) -> None:
        """Chuyển tin cho mọi người trừ người gửi."""
        source = self.members[sender]
        if lost := source.inbound.observe(seq).lost:
            log.info("udp: mất %d gói từ %s", lost, source.nick)
        line = f"{source.nick}: {text}"
        for addr, member in self.members.items():
            if addr == sender:
                continue
            # Gán số TRƯỚC khi mô phỏng mất gói để người nhận thấy khoảng trống
            # ở chiều này; gói đã mất trên đường tới server thì không được gán số.
            member.sent += 1
            if not self.drop():
                self.send(pack(MSG, member.sent, line), addr)


def start_server_in_background(
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    loss: float = 0.0,
    seed: int | None = None,
    echo: bool = False,
) -> tuple[Callable[[], None], int]:
    """Chạy server UDP trong luồng nền, trả ``(stop_fn, cổng thật)``."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind((host, port))  # cổng bận: ném OSError ngay tại đây
    except OSError:
        sock.close()
        raise
    server = _UdpServer(sock, loss, seed, echo)
    thread = threading.Thread(target=server.serve, name="udp-server", daemon=True)
    thread.start()

    def stop() -> None:
        server.stopping.set()
        thread.join(1.5)
        sock.close()

    return stop, sock.getsockname()[1]


class _UdpClient:
    """Phía client: một socket, một luồng nhận, số thứ tự cho tin gửi đi."""

    def __init__(self, host: str, port: int, nick: str) -> None:
        self.nick = nick
        self.seq = 0
        self.tracker = SeqTracker()
        self.confirmed = threading.Event()
        self.closing = threading.Event()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.connect((host, port))  # chỉ ghi nhớ địa chỉ, chưa gửi gì
        except OSError:
            self.sock.close()
            raise

    def send(self, kind: int, text: str = "", seq: int = 0) -> None:
        try:
            self.sock.send(pack(kind, seq, text))
        except OSError as exc:
            print(f"! Không gửi được: {exc}", flush=True)

    def say(self, text: str) -> None:
        # Kiểm tra trước khi tăng số, để tin bị bỏ không bị tính là mất gói.
        if len(text.encode("utf-8", errors="replace")) > MAX_TEXT:
            print(f"! Tin quá dài (tối đa {MAX_TEXT} byte), không gửi", flush=True)
            return
        self.seq += 1
        self.send(MSG, text, self.seq)

    def recv(self, timeout: float) -> tuple[int, int, str] | None:
        self.sock.settimeout(timeout)
        return unpack(self.sock.recv(MAX_DATAGRAM))

    def join(self) -> None:
        """Gửi JOIN (có gửi lại) tới khi server xác nhận, không thì ném OSError."""
        for _ in range(JOIN_ATTEMPTS):
            self.send(JOIN, self.nick)
            deadline = time.monotonic() + JOIN_WAIT
            while (left := deadline - time.monotonic()) > 0:
                try:
                    packet = self.recv(left)
                except TimeoutError:
                    break
                except ConnectionError:
                    time.sleep(left)  # chưa có ai nghe ở cổng này, thử lại sau
                    break
                if packet and packet[0] == JOIN:
                    return
        raise ConnectionRefusedError(
            "Server UDP không trả lời: server chưa chạy, hoặc đang chạy --echo "
            "(chế độ chỉ để đo đạc)"
        )

    def receive_loop(self) -> None:
        while not self.closing.is_set():
            try:
                packet = self.recv(0.1)
            except TimeoutError:
                continue
            except OSError:
                time.sleep(0.1)  # server đã tắt; lỗi sẽ báo khi gửi
                continue
            if packet and packet[0] == JOIN:
                self.confirmed.set()
            elif packet and packet[0] == MSG:
                self.show(packet[1], packet[2])

    def show(self, seq: int, text: str) -> None:
        result = self.tracker.observe(seq)
        if result.status == "gap":
            print(f"! Mất {result.lost} gói trước gói số {seq}", flush=True)
        elif result.status == "late":
            print(f"! Gói số {seq} đến muộn (sai thứ tự)", flush=True)
        if result.status != "dup":
            print(text, flush=True)

    def sync(self) -> None:
        """Chờ tối đa 2 s để nhận nốt bằng cách xin server xác nhận JOIN lần nữa.

        UDP không bảo đảm thứ tự: trên loopback xác nhận thường về sau các gói
        server đã gửi trước đó, nên đây chỉ là cố gắng tốt nhất.
        """
        self.confirmed.clear()
        for _ in range(JOIN_ATTEMPTS):
            self.send(JOIN, self.nick)
            if self.confirmed.wait(JOIN_WAIT):
                return


def run_client(
    host: str, port: int, nick: str | None = None, burst: int | None = None
) -> None:
    """Vào phòng, gửi ``burst`` tin đánh số (nếu có) rồi gửi từng dòng stdin."""
    client = _UdpClient(host, port, nick or "")
    try:
        client.join()
        receiver = threading.Thread(target=client.receive_loop, daemon=True)
        receiver.start()
        try:
            for i in range(1, (burst or 0) + 1):
                client.say(f"tin số {i}/{burst}")
            for line in sys.stdin:
                if text := line.rstrip("\r\n"):
                    client.say(text)
            client.sync()
        finally:
            client.send(LEAVE)
            client.closing.set()
            receiver.join(1)
            print(client.tracker.summary(), flush=True)
    finally:
        client.sock.close()
