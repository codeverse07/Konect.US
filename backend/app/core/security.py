from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import math
import secrets
import threading
import time
from typing import Any, Dict, Optional, Tuple

import bcrypt
from jose import JWTError, jwt

from app.core.config import get_settings

settings = get_settings()

# Lazily computed dummy bcrypt hash so module import stays fast while keeping uniform timing on unknown accounts
_dummy_password_hash: Optional[str] = None
_dummy_hash_lock = threading.Lock()


def _get_dummy_password_hash() -> str:
    global _dummy_password_hash
    if _dummy_password_hash is None:
        with _dummy_hash_lock:
            if _dummy_password_hash is None:
                _dummy_password_hash = bcrypt.hashpw(
                    b"konect-timing-shield-dummy", bcrypt.gensalt(rounds=12)
                ).decode("utf-8")
    return _dummy_password_hash


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def dummy_verify_password(plain_password: str) -> None:
    """Runs constant-cost bcrypt work for missing/non-matching accounts to mitigate timing enumeration."""
    verify_password(plain_password, _get_dummy_password_hash())


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_secure_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def create_access_token(
    subject: str,
    token_version: int = 1,
    expires_delta: Optional[timedelta] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload: Dict[str, Any] = {
        "sub": subject,
        "ver": token_version,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": secrets.token_hex(12),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter with bounded memory pruning."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60, max_keys: int = 10000):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._hits: Dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()
        self._last_prune = time.monotonic()

    def _prune_locked(self, now: float) -> None:
        if len(self._hits) < self.max_keys and (now - self._last_prune) < max(self.window_seconds, 60):
            return
        cutoff = now - self.window_seconds
        expired = [k for k, ts in self._hits.items() if not ts or ts[-1] <= cutoff]
        for k in expired:
            del self._hits[k]
        # Hard cap safeguard against random-key memory flood
        if len(self._hits) > self.max_keys:
            overflow = len(self._hits) - self.max_keys
            for k in list(self._hits.keys())[:overflow]:
                del self._hits[k]
        self._last_prune = now

    def check_with_retry(self, key: str) -> Tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            cutoff = now - self.window_seconds
            bucket = [t for t in self._hits.get(key, []) if t > cutoff]
            if len(bucket) >= self.max_requests:
                self._hits[key] = bucket
                retry_after = max(1, math.ceil(self.window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            self._hits[key] = bucket
            return True, 0

    def check(self, key: str) -> bool:
        allowed, _ = self.check_with_retry(key)
        return allowed

    def reset(self, key: Optional[str] = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


class LoginLockoutTracker:
    """Tracks failed login attempts per identifier to block brute-force and credential-stuffing attacks."""

    def __init__(self, max_failures: int = 5, lockout_seconds: int = 900, max_keys: int = 10000):
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self.max_keys = max_keys
        self._failures: Dict[str, list[float]] = {}
        self._locked_until: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._last_prune = time.monotonic()

    def _prune_locked(self, now: float) -> None:
        if len(self._failures) < self.max_keys and len(self._locked_until) < self.max_keys and (now - self._last_prune) < 120:
            return
        cutoff = now - self.lockout_seconds
        for k in [k for k, until in self._locked_until.items() if until <= now]:
            del self._locked_until[k]
        for k in [k for k, ts in self._failures.items() if not ts or ts[-1] <= cutoff]:
            del self._failures[k]
        if len(self._failures) > self.max_keys:
            for k in list(self._failures.keys())[: len(self._failures) - self.max_keys]:
                del self._failures[k]
        self._last_prune = now

    def is_locked(self, key: str) -> Tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            until = self._locked_until.get(key)
            if until and until > now:
                return True, max(1, math.ceil(until - now))
            if until:
                del self._locked_until[key]
            return False, 0

    def record_failure(self, key: str) -> Tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            cutoff = now - self.lockout_seconds
            bucket = [t for t in self._failures.get(key, []) if t > cutoff]
            bucket.append(now)
            if len(bucket) >= self.max_failures:
                self._failures.pop(key, None)
                self._locked_until[key] = now + self.lockout_seconds
                return True, self.lockout_seconds
            self._failures[key] = bucket
            return False, 0

    def record_success(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def reset(self, key: Optional[str] = None) -> None:
        with self._lock:
            if key is None:
                self._failures.clear()
                self._locked_until.clear()
            else:
                self._failures.pop(key, None)
                self._locked_until.pop(key, None)


rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.RATE_LIMIT_REQUESTS_PER_MINUTE,
    window_seconds=60,
)
register_ip_limiter = SlidingWindowRateLimiter(
    max_requests=settings.AUTH_REGISTER_IP_LIMIT,
    window_seconds=settings.AUTH_REGISTER_WINDOW_SECONDS,
)
register_id_limiter = SlidingWindowRateLimiter(
    max_requests=settings.AUTH_REGISTER_ID_LIMIT,
    window_seconds=settings.AUTH_REGISTER_WINDOW_SECONDS,
)
login_ip_limiter = SlidingWindowRateLimiter(
    max_requests=settings.AUTH_LOGIN_IP_LIMIT,
    window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
)
login_lockout = LoginLockoutTracker(
    max_failures=settings.AUTH_LOGIN_ID_MAX_FAILURES,
    lockout_seconds=settings.AUTH_LOGIN_LOCKOUT_SECONDS,
)
password_ip_limiter = SlidingWindowRateLimiter(
    max_requests=settings.AUTH_PASSWORD_IP_LIMIT,
    window_seconds=settings.AUTH_PASSWORD_WINDOW_SECONDS,
)
password_id_limiter = SlidingWindowRateLimiter(
    max_requests=settings.AUTH_PASSWORD_ID_LIMIT,
    window_seconds=settings.AUTH_PASSWORD_WINDOW_SECONDS,
)
verify_ip_limiter = SlidingWindowRateLimiter(
    max_requests=settings.AUTH_VERIFY_IP_LIMIT,
    window_seconds=settings.AUTH_VERIFY_WINDOW_SECONDS,
)
