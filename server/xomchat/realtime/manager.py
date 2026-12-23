"""``ConnectionManager``: sổ các WebSocket đang mở và bộ đẩy sự kiện (Notifier).

Hợp đồng ``Notifier`` của tầng services:
``await send_to_users(user_ids, frame)`` gửi ``frame`` tới *mọi* kết nối của các
user (một user có thể mở nhiều tab).

Cách tránh gửi đồng thời trên một socket: Starlette không cho hai coroutine
cùng ``send`` trên một WebSocket. Ta chọn **một ``asyncio.Lock`` cho mỗi socket**
(thay vì hàng đợi gửi riêng + task nền) vì đơn giản hơn: không phải quản lý
vòng đời task, thứ tự gửi vẫn đúng theo thứ tự chiếm khoá, và lỗi gửi được báo
ngay cho nơi gọi. Đổi lại, một client chậm có thể giữ khoá; để nó không chặn
cả server, mỗi lần gửi có hạn chót ``SEND_TIMEOUT`` giây, quá hạn thì gỡ kết nối.

Hạn chế: ``send_to_users`` chờ mọi socket đích (``asyncio.gather``) nên một
client chậm có thể làm thao tác phát (và request/lệnh đang phát sự kiện) bị
trễ tới ``SEND_TIMEOUT`` (5 s) trước khi socket đó bị gỡ.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from starlette.websockets import WebSocket

logger = logging.getLogger(__name__)

SEND_TIMEOUT = 5.0  # giây tối đa cho một lần gửi tới một socket
CLOSE_INTERNAL = 1011  # mã đóng "lỗi máy chủ" khi gỡ socket chết
CLOSE_UNAUTHORIZED = 4401  # token sai/hết hạn/đã đăng xuất: client không nối lại


def encode(frame: dict[str, Any]) -> str:
    """Tuần tự hoá frame thành JSON giữ nguyên tiếng Việt (không escape).

    Chuỗi có surrogate lẻ không mã hoá UTF-8 được: khi đó escape toàn bộ.
    """
    text = json.dumps(frame, ensure_ascii=False, separators=(",", ":"))
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(frame, ensure_ascii=True, separators=(",", ":"))
    return text


class ConnectionManager:
    """Quản lý kết nối WebSocket theo user và đẩy frame song song."""

    def __init__(self) -> None:
        self._sockets: dict[int, set[WebSocket]] = defaultdict(set)
        self._locks: dict[WebSocket, asyncio.Lock] = {}
        self._tokens: dict[WebSocket, tuple[int, str]] = {}  # ws -> (user, token)
        self._closing: dict[WebSocket, asyncio.Task] = {}  # đang đóng

    # --- sổ kết nối ---------------------------------------------------------

    def register(
        self, user_id: int, ws: WebSocket, token: str | None = None
    ) -> None:
        """Ghi nhận một kết nối của ``user_id``, mở bằng ``token``."""
        self._sockets[user_id].add(ws)
        self._locks[ws] = asyncio.Lock()
        if token is not None:
            self._tokens[ws] = (user_id, token)

    def unregister(self, user_id: int, ws: WebSocket) -> None:
        """Gỡ một kết nối; gỡ lần nữa (hoặc socket chưa đăng ký) là vô hại."""
        sockets = self._sockets.get(user_id)
        if sockets is not None:
            sockets.discard(ws)
            if not sockets:
                del self._sockets[user_id]
        self._locks.pop(ws, None)
        self._tokens.pop(ws, None)

    def is_registered(self, ws: WebSocket) -> bool:
        """Socket còn trong sổ (chưa bị gỡ)."""
        return ws in self._locks

    def count(self, user_id: int) -> int:
        """Số kết nối đang mở của một user."""
        return len(self._sockets.get(user_id, ()))

    def total(self) -> int:
        """Tổng số kết nối đang mở."""
        return len(self._locks)

    # --- gửi ----------------------------------------------------------------

    async def send_text(self, user_id: int, ws: WebSocket, text: str) -> bool:
        """Gửi một chuỗi tới một socket (có khoá, có hạn chót).

        Trả False và gỡ socket khỏi sổ nếu gửi lỗi (client đã đi mất).
        """
        lock = self._locks.get(ws)
        if lock is None:  # đã bị gỡ
            return False
        try:
            async with lock:
                if ws not in self._locks:  # bị gỡ trong lúc chờ khoá
                    return False
                await asyncio.wait_for(ws.send_text(text), SEND_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - mọi lỗi gửi đều nghĩa là socket chết
            logger.info("Gỡ kết nối lỗi của user %s: %r", user_id, exc)
            await self._drop(user_id, ws)
            return False
        return True

    async def send_to_socket(
        self, user_id: int, ws: WebSocket, frame: dict[str, Any]
    ) -> bool:
        """Gửi một frame (ack/error) tới đúng một socket."""
        return await self.send_text(user_id, ws, encode(frame))

    async def send_to_users(
        self, user_ids: Iterable[int], frame: dict[str, Any]
    ) -> None:
        """Gửi ``frame`` tới mọi kết nối của các user, song song.

        JSON được tạo một lần rồi dùng chung cho mọi socket.
        """
        text = encode(frame)
        targets = [
            (uid, ws)
            for uid in dict.fromkeys(user_ids)
            for ws in tuple(self._sockets.get(uid, ()))
        ]
        if targets:
            await asyncio.gather(
                *(self.send_text(uid, ws, text) for uid, ws in targets),
                return_exceptions=True,
            )

    async def close_token(self, token: str, code: int = CLOSE_UNAUTHORIZED) -> None:
        """Gỡ rồi đóng mọi socket mở bằng ``token``; lỗi từng socket bị bỏ qua.

        Gỡ hết khỏi sổ *trước* mọi ``await`` để chúng không nhận thêm sự kiện.
        """
        owned = [(uid, ws) for ws, (uid, t) in self._tokens.items() if t == token]
        for uid, ws in owned:
            self.unregister(uid, ws)
        tasks = [self._start_close(ws, code) for _, ws in owned]
        if tasks:
            await asyncio.wait(tasks)

    async def wait_closed(self, ws: WebSocket) -> None:
        """Chờ frame đóng của ``ws`` gửi xong (nếu đang đóng)."""
        task = self._closing.get(ws)
        if task is not None:
            await asyncio.wait([task])

    def _start_close(self, ws: WebSocket, code: int) -> asyncio.Task:
        """Tạo task đóng ``ws`` và ghi lại để :meth:`wait_closed` chờ được."""
        task = asyncio.create_task(self._close(ws, code))
        self._closing[ws] = task
        task.add_done_callback(lambda _: self._closing.pop(ws, None))
        return task

    async def _close(self, ws: WebSocket, code: int) -> None:
        """Đóng một socket có hạn chót."""
        try:
            await asyncio.wait_for(ws.close(code=code), SEND_TIMEOUT)
        except Exception:  # noqa: BLE001 - đã chết thì thôi
            pass

    async def close_all(self, code: int = 1001) -> None:
        """Đóng mọi kết nối (dùng khi tắt server); lỗi từng socket bị bỏ qua."""
        sockets = [ws for group in self._sockets.values() for ws in group]
        await asyncio.gather(
            *(asyncio.wait_for(ws.close(code=code), SEND_TIMEOUT) for ws in sockets),
            return_exceptions=True,
        )

    async def _drop(self, user_id: int, ws: WebSocket) -> None:
        """Gỡ socket chết khỏi sổ và cố đóng nó để vòng nhận kết thúc."""
        self.unregister(user_id, ws)
        await asyncio.wait([self._start_close(ws, CLOSE_INTERNAL)])
