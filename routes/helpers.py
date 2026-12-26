"""Small utilities shared by the route modules."""
import time
from collections import defaultdict, deque
from decimal import Decimal, InvalidOperation
from functools import wraps
from threading import Lock
from urllib.parse import urlsplit

from flask import abort, request
from flask_login import current_user, login_required


def role_required(role):
    """Require a signed-in user with this role. Everyone else gets 403."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def safe_next(target):
    """Only allow redirects to paths on this site."""
    if not target or not target.startswith("/") or "\\" in target:
        return None
    parts = urlsplit(target)
    return target if not parts.scheme and not parts.netloc else None


def decimal_arg(name):
    raw = request.args.get(name, "").strip()
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    return value if value.is_finite() and 0 <= value < 10_000_000 else None


def page_arg():
    return min(max(request.args.get("page", 1, type=int), 1), 100_000)


class RateLimiter:
    """Counts recent events per key, in memory, for this process only."""

    def __init__(self):
        self._events = defaultdict(deque)
        self._lock = Lock()

    def _recent(self, key, window):
        events = self._events[key]
        while events and events[0] < time.monotonic() - window:
            events.popleft()
        return events

    def is_blocked(self, key, limit, window):
        with self._lock:
            blocked = len(self._recent(key, window)) >= limit
            if not self._events[key]:
                del self._events[key]
            return blocked

    def record(self, key):
        with self._lock:
            self._events[key].append(time.monotonic())

    def clear(self, key):
        with self._lock:
            self._events.pop(key, None)
