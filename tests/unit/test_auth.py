import pytest
from argon2 import PasswordHasher

from observatorio.config import AdminSettings
from observatorio.data.db import Database
from observatorio.data.repositories import AdminUserRepository
from observatorio.services.auth import AuthError, AuthService, LoginOutcome

PASSWORD = "garza-blanca-1"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def users(db: Database) -> AdminUserRepository:
    return AdminUserRepository(db)


@pytest.fixture
def auth(users: AdminUserRepository, clock: Clock) -> AuthService:
    # Cheap hashing parameters keep the tests fast; the app uses argon2's defaults.
    hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    return AuthService(users, AdminSettings(), clock=clock, hasher=hasher)


def test_first_admin_is_created_once(auth: AuthService, users: AdminUserRepository) -> None:
    assert auth.needs_setup()

    assert auth.create_first_admin(" Ana ", PASSWORD, PASSWORD) == "ana"

    assert not auth.needs_setup()
    stored = users.password_hash("ana")
    assert stored is not None and stored.startswith("$argon2id$")
    assert PASSWORD not in stored
    with pytest.raises(AuthError) as error:
        auth.create_first_admin("beto", PASSWORD, PASSWORD)
    assert error.value.key == "admin.error.setup_done"


@pytest.mark.parametrize(
    ("username", "password", "confirm", "key"),
    [
        ("a", PASSWORD, PASSWORD, "admin.error.username_format"),
        ("ana maría", PASSWORD, PASSWORD, "admin.error.username_format"),
        ("ana", "corta", "corta", "admin.error.password_length"),
        ("ana", PASSWORD, PASSWORD + "x", "admin.error.password_mismatch"),
    ],
)
def test_new_accounts_are_validated(
    auth: AuthService, username: str, password: str, confirm: str, key: str
) -> None:
    with pytest.raises(AuthError) as error:
        auth.create_admin(username, password, confirm)
    assert error.value.key == key


def test_usernames_are_unique_ignoring_case(auth: AuthService) -> None:
    auth.create_admin("ñandú", PASSWORD, PASSWORD)
    with pytest.raises(AuthError) as error:
        auth.create_admin("ÑANDÚ", PASSWORD, PASSWORD)
    assert error.value.key == "admin.error.username_taken"


def test_login_accepts_only_the_right_password(auth: AuthService) -> None:
    auth.create_admin("ana", PASSWORD, PASSWORD)

    assert auth.login("ANA", PASSWORD).outcome is LoginOutcome.OK
    assert auth.login("ana", "otra-clave").outcome is LoginOutcome.INVALID
    assert auth.login("nadie", PASSWORD).outcome is LoginOutcome.INVALID


def test_five_failures_lock_the_account_for_five_minutes(auth: AuthService, clock: Clock) -> None:
    auth.create_admin("ana", PASSWORD, PASSWORD)
    results = [auth.login("ana", "mala") for _ in range(5)]
    assert [r.outcome for r in results] == [LoginOutcome.INVALID] * 4 + [LoginOutcome.LOCKED]

    clock.now += 60
    locked = auth.login("ana", PASSWORD)  # even the right password is refused
    assert locked.outcome is LoginOutcome.LOCKED
    assert locked.retry_in_s == pytest.approx(240)

    clock.now += 241
    assert auth.login("ana", PASSWORD).outcome is LoginOutcome.OK


def test_unknown_usernames_lock_like_real_ones(auth: AuthService) -> None:
    outcomes = [auth.login("nadie", "x").outcome for _ in range(5)]
    assert outcomes[-1] is LoginOutcome.LOCKED  # no hint that the account does not exist


def test_successful_login_clears_previous_failures(auth: AuthService) -> None:
    auth.create_admin("ana", PASSWORD, PASSWORD)
    for _ in range(4):
        auth.login("ana", "mala")
    auth.login("ana", PASSWORD)

    assert auth.login("ana", "mala").outcome is LoginOutcome.INVALID


def test_inactive_accounts_cannot_log_in(auth: AuthService) -> None:
    auth.create_admin("ana", PASSWORD, PASSWORD)
    auth.create_admin("beto", PASSWORD, PASSWORD)

    auth.deactivate("beto", acting_user="ana")

    assert auth.login("beto", PASSWORD).outcome is LoginOutcome.INVALID
    with pytest.raises(AuthError):
        auth.deactivate("ana", acting_user="ana")


def test_change_password_requires_the_current_one(auth: AuthService) -> None:
    auth.create_admin("ana", PASSWORD, PASSWORD)
    with pytest.raises(AuthError) as error:
        auth.change_password("ana", "mala", "nueva-clave-1", "nueva-clave-1")
    assert error.value.key == "admin.error.current_password"

    auth.change_password("ana", PASSWORD, "nueva-clave-1", "nueva-clave-1")

    assert auth.login("ana", "nueva-clave-1").outcome is LoginOutcome.OK
