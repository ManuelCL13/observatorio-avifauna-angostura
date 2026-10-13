"""Admin authentication (RF-12): argon2id password hashes and a lockout after repeated
failed attempts.

Failed attempts are counted per username in memory: a kiosk restart clears them, which
is fine for a device that only staff can restart. Unknown usernames are counted (and
verified against a dummy hash) exactly like real ones, so the login screen never
reveals which accounts exist.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from observatorio.config import AdminSettings
from observatorio.data.repositories import AdminUserRepository
from observatorio.data.schemas import AdminAccount

log = logging.getLogger(__name__)

USERNAME_PATTERN = re.compile(r"^[a-z0-9ñáéíóúü._-]{3,32}$")
MAX_PASSWORD_LENGTH = 128


class AuthError(ValueError):
    """A rejected admin action; ``key`` is the i18n message to show."""

    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


class LoginOutcome(StrEnum):
    OK = "ok"
    INVALID = "invalid"
    LOCKED = "locked"


@dataclass(frozen=True, slots=True)
class LoginResult:
    outcome: LoginOutcome
    username: str = ""
    retry_in_s: float = 0.0  # LOCKED: time until the next attempt is allowed


@dataclass(slots=True)
class _Failures:
    count: int = 0
    locked_until: float = 0.0


def normalize_username(username: str) -> str:
    return username.strip().lower()


class AuthService:
    def __init__(
        self,
        users: AdminUserRepository,
        settings: AdminSettings,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = datetime.now,
        hasher: PasswordHasher | None = None,
    ) -> None:
        self._users = users
        self._settings = settings
        self._clock = clock
        self._now = now
        self._hasher = hasher or PasswordHasher()
        self._dummy_hash: str | None = None
        self._failures: dict[str, _Failures] = {}

    @property
    def min_password_length(self) -> int:
        return self._settings.min_password_length

    # --- Accounts --------------------------------------------------------------------

    def needs_setup(self) -> bool:
        """No active admin yet: the lock icon offers the first-use screen."""
        return self._users.count_active() == 0

    def accounts(self) -> list[AdminAccount]:
        return self._users.accounts()

    def create_first_admin(self, username: str, password: str, confirm: str) -> str:
        if not self.needs_setup():
            raise AuthError("admin.error.setup_done")
        return self.create_admin(username, password, confirm)

    def create_admin(self, username: str, password: str, confirm: str) -> str:
        """Validate and store a new account; returns the normalized username."""
        name = normalize_username(username)
        if not USERNAME_PATTERN.match(name):
            raise AuthError("admin.error.username_format")
        if self._users.exists(name):
            raise AuthError("admin.error.username_taken")
        self._check_new_password(password, confirm)
        self._users.add(name, self._hasher.hash(password), self._now())
        log.info("Admin account created: %s", name)
        return name

    def change_password(self, username: str, current: str, new: str, confirm: str) -> None:
        stored = self._users.password_hash(username)
        if stored is None or not self._verify(stored, current):
            raise AuthError("admin.error.current_password")
        self._check_new_password(new, confirm)
        self._users.set_password_hash(username, self._hasher.hash(new))
        log.info("Admin password changed: %s", username)

    def deactivate(self, username: str, acting_user: str) -> None:
        if username == acting_user:
            raise AuthError("admin.error.deactivate_self")
        self._users.set_active(username, False)
        log.info("Admin account deactivated: %s (by %s)", username, acting_user)

    def _check_new_password(self, password: str, confirm: str) -> None:
        if not self._settings.min_password_length <= len(password) <= MAX_PASSWORD_LENGTH:
            raise AuthError("admin.error.password_length", n=self._settings.min_password_length)
        if password != confirm:
            raise AuthError("admin.error.password_mismatch")

    # --- Login -----------------------------------------------------------------------

    def login(self, username: str, password: str) -> LoginResult:
        name = normalize_username(username)
        now = self._clock()
        failures = self._failures.setdefault(name, _Failures())
        if failures.locked_until > now:
            return LoginResult(LoginOutcome.LOCKED, name, failures.locked_until - now)

        stored = self._users.password_hash(name)
        if stored is not None and self._verify(stored, password):
            del self._failures[name]
            if self._hasher.check_needs_rehash(stored):  # hashing parameters were raised
                self._users.set_password_hash(name, self._hasher.hash(password))
            log.info("Admin login: %s", name)
            return LoginResult(LoginOutcome.OK, name)
        if stored is None:
            self._verify(self._dummy(), password)  # same cost: no hint that it is unknown

        failures.count += 1
        log.warning("Failed admin login for %r (%d)", name, failures.count)
        if failures.count >= self._settings.max_login_attempts:
            failures.count = 0
            lockout_s = self._settings.lockout_min * 60
            failures.locked_until = now + lockout_s
            log.warning("Admin login locked for %r for %.0f s", name, lockout_s)
            return LoginResult(LoginOutcome.LOCKED, name, lockout_s)
        return LoginResult(LoginOutcome.INVALID, name)

    def _verify(self, stored: str, password: str) -> bool:
        try:
            return self._hasher.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False

    def _dummy(self) -> str:
        if self._dummy_hash is None:
            self._dummy_hash = self._hasher.hash("dummy password for unknown users")
        return self._dummy_hash
