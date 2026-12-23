"""Kiểm thử TokenBucket và Cooldown với đồng hồ giả."""

from __future__ import annotations

from xomchat.ratelimit import Cooldown, TokenBucket


class FakeClock:
    """Đồng hồ giả: tự tăng thời gian bằng ``advance``."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_bucket_allows_burst_then_blocks():
    clock = FakeClock()
    bucket = TokenBucket(rate=5, capacity=10, clock=clock)
    assert [bucket.allow() for _ in range(10)] == [True] * 10
    assert bucket.allow() is False


def test_bucket_refills_over_time():
    clock = FakeClock()
    bucket = TokenBucket(rate=5, capacity=10, clock=clock)
    for _ in range(10):
        bucket.allow()
    clock.advance(0.2)  # nạp 1 token
    assert bucket.allow() is True
    assert bucket.allow() is False
    clock.advance(0.4)  # nạp 2 token
    assert [bucket.allow() for _ in range(3)] == [True, True, False]


def test_bucket_never_exceeds_capacity():
    clock = FakeClock()
    bucket = TokenBucket(rate=5, capacity=3, clock=clock)
    clock.advance(1000)
    assert [bucket.allow() for _ in range(4)] == [True, True, True, False]


def test_cooldown_blocks_within_window_per_key():
    clock = FakeClock()
    cd = Cooldown(10, clock=clock)
    assert cd.try_acquire("an") is True
    assert cd.try_acquire("an") is False
    assert cd.try_acquire("binh") is True  # khoá khác không bị ảnh hưởng
    clock.advance(9.9)
    assert cd.try_acquire("an") is False
    clock.advance(0.2)
    assert cd.try_acquire("an") is True


def test_cooldown_prunes_expired_keys():
    clock = FakeClock()
    cd = Cooldown(1, clock=clock)
    for i in range(Cooldown._PRUNE_SIZE):
        cd.try_acquire(i)
    clock.advance(5)
    cd.try_acquire("moi")
    assert len(cd._last) == 1
