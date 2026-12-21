import threading
import time
from collections import deque

from fastapi import HTTPException, Request, status

_WINDOW_SECONDS = 60
_MAX_ATTEMPTS = 5
_MAX_TRACKED_KEYS = 10_000

# In-process only - resets on restart and isn't shared across multiple backend instances.
# Fine for a single-instance deployment; move this to Redis (or a reverse-proxy/WAF rate
# limit) before running more than one backend process.
_attempts: dict[str, deque[float]] = {}
_lock = threading.Lock()


def _prune(now: float) -> None:
    """Drops keys whose attempts have all expired so the dict can't grow without bound
    (previously every distinct IP+username ever seen stayed in memory forever)."""
    cutoff = now - _WINDOW_SECONDS
    for key in [k for k, q in _attempts.items() if not q or q[-1] <= cutoff]:
        del _attempts[key]


def enforce_login_rate_limit(request: Request, username: str) -> None:
    """Keyed on IP + the attempted username, not just IP, so one person mistyping their
    own password repeatedly doesn't get blocked by someone else's attempts on the same
    network - but a script trying many passwords against one account still gets caught.
    Each check is O(1) amortised: only the oldest entries of one key's deque are popped."""
    client_ip = request.client.host if request.client else "unknown"
    key = f"{client_ip}:{username.strip().lower()}"
    now = time.monotonic()
    cutoff = now - _WINDOW_SECONDS
    with _lock:
        if len(_attempts) > _MAX_TRACKED_KEYS:
            _prune(now)
        attempts = _attempts.setdefault(key, deque())
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if len(attempts) >= _MAX_ATTEMPTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many login attempts - please wait a minute and try again",
                headers={"Retry-After": str(_WINDOW_SECONDS)},
            )
        attempts.append(now)


def reset_rate_limits() -> None:
    """Clears all counters (used by tests)."""
    with _lock:
        _attempts.clear()
