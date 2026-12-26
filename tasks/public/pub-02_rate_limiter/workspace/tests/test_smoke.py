from rate_limiter import RollingWindowLimiter, TokenBucketLimiter


def test_smoke_rolling_window():
    now = [0.0]
    limiter = RollingWindowLimiter(limit=2, window_seconds=10.0, clock=lambda: now[0])
    assert limiter.allow("acme").allowed is True
    assert limiter.allow("acme").allowed is True
    assert limiter.allow("acme").allowed is False


def test_smoke_token_bucket():
    now = [0.0]
    limiter = TokenBucketLimiter(capacity=2.0, refill_rate=1.0, clock=lambda: now[0])
    assert limiter.allow("acme").allowed is True
    assert limiter.allow("acme").allowed is True
    assert limiter.allow("acme").allowed is False
