"""Luật của phòng chat, tách hẳn khỏi mạng.

``ChatRoom`` không đụng tới socket: mỗi lời gọi nhận vào một sự kiện và trả về
danh sách ``(id người nhận, dòng cần gửi)``. Nhờ vậy ba server (đa luồng,
selectors, asyncio) dùng chung đúng một bộ luật và chỉ khác nhau ở cách phục vụ
nhiều kết nối; phần luật cũng kiểm thử được mà không cần mạng.

Đổi lại, lớp này không an toàn khi nhiều luồng cùng gọi: server đa luồng phải
tự bọc bằng khoá.
"""

import re
import unicodedata

Outgoing = list[tuple[int, str]]

_NICK = re.compile(r"\w{1,20}")


class ChatRoom:
    """Một phòng chat: danh sách thành viên và các lệnh."""

    def __init__(self) -> None:
        self._names: dict[int, str] = {}
        self._guests = 0

    def __contains__(self, client_id: object) -> bool:
        return client_id in self._names

    def join(self, client_id: int) -> Outgoing:
        """Thêm người mới với tên ``khachN`` và báo cho cả phòng."""
        name = self._next_guest_name()
        notice = self._broadcast(f"* {name} đã vào phòng")
        self._names[client_id] = name
        welcome = f"* Chào {name}! Lệnh: /nick <tên>, /list, /quit"
        return [(client_id, welcome), *notice]

    def handle_line(self, client_id: int, line: str) -> Outgoing:
        """Xử lý một dòng của thành viên. ``/quit`` xoá luôn người đó khỏi phòng."""
        if client_id not in self._names or not line.strip():
            return []
        if not line.startswith("/"):
            text = f"{self._names[client_id]}: {line}"
            return self._broadcast(text, skip=client_id)
        command, _, argument = line.partition(" ")
        if command == "/nick":
            return self._rename(client_id, argument.strip())
        if command == "/list":
            names = ", ".join(self._names.values())
            return [(client_id, f"* Đang có {len(self._names)} người: {names}")]
        if command == "/quit":
            return [(client_id, "* Tạm biệt"), *self.leave(client_id)]
        return [(client_id, f"! Không có lệnh {command}")]

    def leave(self, client_id: int) -> Outgoing:
        """Xoá thành viên; gọi lại cho người đã rời thì không làm gì."""
        name = self._names.pop(client_id, None)
        if name is None:
            return []
        return self._broadcast(f"* {name} đã rời phòng")

    def _rename(self, client_id: int, nick: str) -> Outgoing:
        # Gộp dấu tổ hợp (NFD) thành ký tự dựng sẵn để tên có dấu hợp lệ.
        nick = unicodedata.normalize("NFC", nick)
        if not _NICK.fullmatch(nick):
            return [(client_id, "! Tên phải gồm 1-20 chữ cái, chữ số hoặc _")]
        if self._is_taken(nick, ignore=client_id):
            return [(client_id, f"! Tên {nick} đã có người dùng")]
        old, self._names[client_id] = self._names[client_id], nick
        return self._broadcast(f"* {old} đổi tên thành {nick}")

    def _is_taken(self, nick: str, ignore: int | None = None) -> bool:
        folded = nick.casefold()
        return any(
            name.casefold() == folded
            for other, name in self._names.items()
            if other != ignore
        )

    def _next_guest_name(self) -> str:
        while True:
            self._guests += 1
            name = f"khach{self._guests}"
            if not self._is_taken(name):
                return name

    def _broadcast(self, line: str, skip: int | None = None) -> Outgoing:
        return [(other, line) for other in self._names if other != skip]
