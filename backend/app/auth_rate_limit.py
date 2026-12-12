"""Lightweight single-process authentication rate limiter."""
import threading
import time
from collections import defaultdict, deque

class AuthRateLimiter:
    def __init__(self):
        self._events = defaultdict(deque)
        self._lock = threading.Lock()

    def _check(self, key, limit, window):
        now = time.monotonic()
        with self._lock:
            events = self._events[key]
            while events and now - events[0] >= window:
                events.popleft()
            if len(events) >= limit:
                retry = max(1, int(window - (now - events[0])))
                return retry
            events.append(now)
            return 0

    def register(self, ip):
        return self._check(("register", ip), 8, 3600)

    def login_failure(self, ip, email):
        return self._check(("login", ip, email.strip().casefold()), 5, 900)

    def login_success(self, ip, email):
        with self._lock:
            self._events.pop(("login", ip, email.strip().casefold()), None)

auth_rate_limiter = AuthRateLimiter()
