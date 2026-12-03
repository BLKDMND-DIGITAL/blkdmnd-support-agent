"""Simple in-memory token bucket per client key (IP or session)."""
import time
from dataclasses import dataclass


@dataclass
class _Bucket:
    tokens: float
    updated: float


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.capacity = float(per_minute)
        self.rate = per_minute / 60.0
        self._buckets: dict[str, _Bucket] = {}

    def allow(self, key: str) -> tuple[bool, float]:
        now = time.monotonic()
        if len(self._buckets) > 10_000:  # bound memory: drop buckets that have fully refilled
            self._buckets = {k: v for k, v in self._buckets.items()
                             if v.tokens + (now - v.updated) * self.rate < self.capacity}
        b = self._buckets.get(key) or _Bucket(self.capacity, now)
        b.tokens = min(self.capacity, b.tokens + (now - b.updated) * self.rate)
        b.updated = now
        self._buckets[key] = b
        if b.tokens >= 1:
            b.tokens -= 1
            return True, 0.0
        return False, round((1 - b.tokens) / self.rate, 2)


def client_key(peer: str | None, forwarded_for: str | None, trust_proxy: bool) -> str:
    """Rate-limit key. Behind a proxy the peer is the proxy, so use the first X-Forwarded-For hop."""
    if trust_proxy and forwarded_for:
        first = forwarded_for.split(",")[0].strip()
        if first:
            return first
    return peer or "anon"
