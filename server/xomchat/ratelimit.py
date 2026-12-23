"""Giới hạn tốc độ thuần Python (không phụ thuộc asyncio, dễ kiểm thử).

Mọi lớp đều nhận ``clock`` để test thay bằng đồng hồ giả.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Hashable


class TokenBucket:
    """Xô token: nạp ``rate`` token/giây, chứa tối đa ``capacity`` token.

    Mỗi thao tác tiêu 1 token. Xô đầy lúc khởi tạo nên cho phép gửi dồn
    (burst) tới ``capacity`` lần rồi mới bị giới hạn theo ``rate``.
    """

    def __init__(
        self,
        rate: float,
        capacity: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.rate = rate
        self.capacity = capacity
        self._clock = clock
        self._tokens = float(capacity)
        self._last = clock()

    def allow(self) -> bool:
        """Trả True và trừ 1 token nếu còn token; ngược lại trả False."""
        now = self._clock()
        elapsed = max(0.0, now - self._last)
        self._last = now
        self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return True
        return False


class Cooldown:
    """Thời gian chờ tối thiểu ``seconds`` giữa hai lần thao tác theo từng khoá."""

    _PRUNE_SIZE = 1024  # dọn các khoá đã hết hạn khi bảng quá lớn

    def __init__(
        self, seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.seconds = seconds
        self._clock = clock
        self._last: dict[Hashable, float] = {}

    def try_acquire(self, key: Hashable) -> bool:
        """True nếu ``key`` được phép (và ghi nhận lần này); False nếu còn trong
        thời gian chờ."""
        now = self._clock()
        last = self._last.get(key)
        if last is not None and now - last < self.seconds:
            return False
        if len(self._last) >= self._PRUNE_SIZE:
            self._prune(now)
        self._last[key] = now
        return True

    def _prune(self, now: float) -> None:
        """Xoá các khoá đã qua thời gian chờ để bảng không phình mãi."""
        self._last = {k: t for k, t in self._last.items() if now - t < self.seconds}


class AttemptLimiter:
    """Tối đa ``limit`` lượt được ghi nhận cho mỗi khoá trong ``window`` giây
    (cửa sổ trượt)."""

    _PRUNE_SIZE = 1024  # dọn các khoá đã hết hạn khi bảng quá lớn

    def __init__(
        self,
        limit: int,
        window: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.window = window
        self._clock = clock
        self._hits: dict[Hashable, deque[float]] = {}
        self._prune_at = self._PRUNE_SIZE

    def is_full(self, key: Hashable) -> bool:
        """True nếu ``key`` đã dùng hết lượt trong cửa sổ hiện tại."""
        hits = self._hits.get(key)
        if hits is None:
            return False
        expired = self._clock() - self.window
        while hits and hits[0] <= expired:
            hits.popleft()
        if not hits:
            del self._hits[key]
        return len(hits) >= self.limit

    def add(self, key: Hashable) -> float:
        """Ghi một lượt cho ``key``; trả mốc thời gian để có thể :meth:`refund`."""
        now = self._clock()
        if len(self._hits) >= self._prune_at:
            self._prune(now)
        self._hits.setdefault(key, deque()).append(now)
        return now

    def refund(self, key: Hashable, stamp: float) -> None:
        """Bỏ một lượt đã ghi (đã hết hạn hoặc bị xoá thì thôi)."""
        hits = self._hits.get(key)
        if hits is not None and stamp in hits:
            hits.remove(stamp)
            if not hits:
                del self._hits[key]

    def clear(self, key: Hashable) -> None:
        """Xoá mọi lượt của ``key``."""
        self._hits.pop(key, None)

    def _prune(self, now: float) -> None:
        """Xoá khoá hết hạn; ngưỡng dọn kế tiếp tăng theo số khoá còn sống."""
        self._hits = {
            k: h for k, h in self._hits.items() if now - h[-1] < self.window
        }
        self._prune_at = max(self._PRUNE_SIZE, 2 * len(self._hits))


class LoginGuard:
    """Chặn dò mật khẩu: giới hạn lượt sai theo cặp (IP, username) và theo IP.

    Lượt thử được ghi *trước* khi kiểm tra mật khẩu (gửi song song không lách
    được) và hoàn lại khi đăng nhập đúng.
    """

    def __init__(
        self,
        per_user: int,
        per_ip: int,
        window: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._pairs = AttemptLimiter(per_user, window, clock)
        self._ips = AttemptLimiter(per_ip, window, clock)

    def try_acquire(self, ip: str, username: str) -> float | None:
        """Ghi một lượt thử và trả mốc của nó; None nếu đã vượt giới hạn
        (lượt bị từ chối không được cộng thêm)."""
        if self._pairs.is_full((ip, username)) or self._ips.is_full(ip):
            return None
        self._pairs.add((ip, username))
        return self._ips.add(ip)

    def succeed(self, ip: str, username: str, stamp: float) -> None:
        """Đăng nhập đúng: xoá bộ đếm của cặp, hoàn lượt vừa ghi của IP."""
        self._pairs.clear((ip, username))
        self._ips.refund(ip, stamp)
