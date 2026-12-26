import math
import pytest

from rate_limiter import RollingWindowLimiter, TokenBucketLimiter


def test_rolling_window_exact_boundary_and_retry_after():
    t = [0.0]
    lim = RollingWindowLimiter(limit=2, window_seconds=10.0, clock=lambda: t[0])

    d1 = lim.allow("t1")
    assert d1.allowed is True and d1.remaining == 1 and d1.retry_after == 0.0

    t[0] = 4.0
    d2 = lim.allow("t1")
    assert d2.allowed is True and d2.remaining == 0 and d2.retry_after == 0.0

    t[0] = 9.5
    d3 = lim.allow("t1")
    assert d3.allowed is False
    assert d3.remaining == 0
    assert d3.retry_after == pytest.approx(0.5)

    # Exact boundary: entry at t=0.0 expires at t=10.0.
    t[0] = 10.0
    d4 = lim.allow("t1")
    assert d4.allowed is True and d4.remaining == 0 and d4.retry_after == 0.0

    # Next earliest expiry is the t=4.0 entry -> expires at t=14.0.
    t[0] = 11.0
    d5 = lim.allow("t1")
    assert d5.allowed is False
    assert d5.retry_after == pytest.approx(3.0)


def test_rolling_window_weighted_cost_and_impossible_cost():
    t = [100.0]
    lim = RollingWindowLimiter(limit=5, window_seconds=10.0, clock=lambda: t[0])

    assert lim.allow("a", cost=2).remaining == 3
    t[0] = 103.0
    assert lim.allow("a", cost=2).remaining == 1
    t[0] = 105.0
    # Needs cost=3, currently used=4 -> must free at least 2 units -> t=100.0 entry frees 2 at 110.0.
    denied = lim.allow("a", cost=3)
    assert denied.allowed is False
    assert denied.remaining == 1
    assert denied.retry_after == pytest.approx(5.0)

    # Needs cost=4 -> must free 3 units -> needs BOTH t=100.0 (2) and t=103.0 (2) -> wait until 113.0.
    denied2 = lim.allow("a", cost=4)
    assert denied2.allowed is False
    assert denied2.retry_after == pytest.approx(8.0)

    # Impossible request (cost > limit) must not mutate state and returns inf retry_after.
    impossible = lim.allow("a", cost=6)
    assert impossible.allowed is False
    assert math.isinf(impossible.retry_after)
    assert lim.allow("a", cost=1).allowed is True


def test_rolling_window_backward_clock_skew_and_tenant_isolation():
    t = [50.0]
    lim = RollingWindowLimiter(limit=2, window_seconds=10.0, clock=lambda: t[0])

    assert lim.allow("alpha").allowed is True
    t[0] = 55.0
    assert lim.allow("alpha").allowed is True

    # Clock jumps backward to 40.0 -> must NOT allow alpha or corrupt retry_after.
    t[0] = 40.0
    d = lim.allow("alpha")
    assert d.allowed is False
    assert d.retry_after == pytest.approx(5.0)

    # Tenant beta is completely isolated and unaffected by alpha's exhaustion or clock floor.
    b1 = lim.allow("beta")
    assert b1.allowed is True and b1.remaining == 1
    assert lim.allow("beta").allowed is True
    assert lim.allow("beta").allowed is False


def test_token_bucket_refill_cap_skew_and_isolation():
    t = [0.0]
    tb = TokenBucketLimiter(capacity=4.0, refill_rate=2.0, clock=lambda: t[0])

    d1 = tb.allow("u1", cost=3.0)
    assert d1.allowed is True and d1.remaining == pytest.approx(1.0) and d1.retry_after == 0.0

    # Denied request does NOT consume tokens.
    d2 = tb.allow("u1", cost=2.0)
    assert d2.allowed is False
    assert d2.remaining == pytest.approx(1.0)
    assert d2.retry_after == pytest.approx(0.5)

    # Advance 0.5s -> refills +1.0 token -> total 2.0 -> allowed!
    t[0] = 0.5
    d3 = tb.allow("u1", cost=2.0)
    assert d3.allowed is True and d3.remaining == pytest.approx(0.0)

    # Backward clock jump -> must NOT lose tokens or produce negative elapsed.
    t[0] = 1.0  # +1.0 token -> tokens=1.0
    assert tb.allow("u1", cost=0.5).remaining == pytest.approx(0.5)
    t[0] = 0.2  # backward!
    d4 = tb.allow("u1", cost=0.5)
    assert d4.allowed is True and d4.remaining == pytest.approx(0.0)

    # Cap at capacity even after huge idle period.
    t[0] = 1000.0
    d5 = tb.allow("u1", cost=1.0)
    assert d5.allowed is True and d5.remaining == pytest.approx(3.0)

    # Cost exceeding capacity is permanently denied with inf retry_after, no mutation.
    d6 = tb.allow("u1", cost=5.0)
    assert d6.allowed is False and math.isinf(d6.retry_after)
    assert d6.remaining == pytest.approx(3.0)

    # Independent tenant u2 starts at full capacity.
    u2 = tb.allow("u2", cost=4.0)
    assert u2.allowed is True and u2.remaining == pytest.approx(0.0)


def test_validation_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        RollingWindowLimiter(limit=0, window_seconds=1.0)
    with pytest.raises(ValueError):
        RollingWindowLimiter(limit=True, window_seconds=1.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        RollingWindowLimiter(limit=1, window_seconds=0.0)
    with pytest.raises(ValueError):
        TokenBucketLimiter(capacity=0.0, refill_rate=1.0)
    with pytest.raises(ValueError):
        TokenBucketLimiter(capacity=1.0, refill_rate=-1.0)

    rw = RollingWindowLimiter(limit=2, window_seconds=5.0, clock=lambda: 0.0)
    tb = TokenBucketLimiter(capacity=2.0, refill_rate=1.0, clock=lambda: 0.0)
    for lim in (rw, tb):
        with pytest.raises(ValueError):
            lim.allow("")
        with pytest.raises(ValueError):
            lim.allow("   ")
        with pytest.raises(ValueError):
            lim.allow("x", cost=0)
        with pytest.raises(ValueError):
            lim.allow("x", cost=True)  # type: ignore[arg-type]
