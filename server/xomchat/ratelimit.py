"""Giới hạn tốc độ thuần Python (không phụ thuộc asyncio, dễ kiểm thử).

Cả hai lớp nhận ``clock`` để test thay bằng đồng hồ giả.
"""

from __future__ import annotations

import time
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
