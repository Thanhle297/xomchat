"""Kiểm thử các bộ giới hạn trong ratelimit với đồng hồ giả."""

from __future__ import annotations

from xomchat.ratelimit import AttemptLimiter, Cooldown, LoginGuard, TokenBucket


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


def test_attempt_limiter_window_and_refund():
    clock = FakeClock()
    lim = AttemptLimiter(2, 10, clock=clock)
    lim.add("an")
    clock.advance(5)
    stamp = lim.add("an")
    assert lim.is_full("an") and not lim.is_full("binh")
    lim.refund("an", stamp)
    assert not lim.is_full("an")
    lim.add("an")
    clock.advance(5.1)  # lượt đầu ra khỏi cửa sổ
    assert not lim.is_full("an")


def test_attempt_limiter_prunes_expired_keys():
    clock = FakeClock()
    lim = AttemptLimiter(5, 1, clock=clock)
    for i in range(AttemptLimiter._PRUNE_SIZE):
        lim.add(i)
    clock.advance(5)
    lim.add("moi")
    assert list(lim._hits) == ["moi"]


def test_login_guard_pair_and_ip_limits():
    clock = FakeClock()
    guard = LoginGuard(per_user=2, per_ip=3, window=10, clock=clock)
    assert guard.try_acquire("ip", "an") is not None
    assert guard.try_acquire("ip", "an") is not None
    assert guard.try_acquire("ip", "an") is None  # cặp đầy
    assert guard.try_acquire("ip2", "an") is not None  # IP khác không bị khoá
    assert guard.try_acquire("ip", "binh") is not None  # lượt từ chối không cộng
    assert guard.try_acquire("ip", "chi") is None  # IP đầy
    clock.advance(10.1)
    assert guard.try_acquire("ip", "an") is not None


def test_login_guard_success_clears_pair_and_refunds_ip():
    clock = FakeClock()
    guard = LoginGuard(per_user=2, per_ip=3, window=10, clock=clock)
    guard.try_acquire("ip", "an")
    stamp = guard.try_acquire("ip", "an")
    guard.succeed("ip", "an", stamp)
    assert guard.try_acquire("ip", "an") is not None
    assert guard.try_acquire("ip", "an") is not None
    assert guard.try_acquire("ip", "binh") is None  # còn 1 lượt sai cũ của IP
