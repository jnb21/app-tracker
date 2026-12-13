import pytest
from argon2 import PasswordHasher

from app.auth.passwords import (
    check_new_password,
    hash_password,
    needs_rehash,
    verify_dummy,
    verify_password,
)
from app.errors import ApiError

PASSWORD = "correct horse battery staple"


# hashing and checking


def test_hash_is_argon2id_and_verifies() -> None:
    stored = hash_password(PASSWORD)

    assert stored.startswith("$argon2id$")
    assert verify_password(stored, PASSWORD)


def test_wrong_password_does_not_verify() -> None:
    assert not verify_password(hash_password(PASSWORD), "correct horse battery stapler")


def test_same_password_hashes_differently_each_time() -> None:
    assert hash_password(PASSWORD) != hash_password(PASSWORD)


def test_garbage_hash_never_verifies() -> None:
    assert not verify_password("not a hash", PASSWORD)
    assert not verify_password("", PASSWORD)


def test_dummy_check_runs_without_error() -> None:
    verify_dummy(PASSWORD)


# rehashing


def test_current_argon2id_hash_does_not_need_rehash() -> None:
    assert not needs_rehash(hash_password(PASSWORD))


def test_weaker_argon2id_hash_needs_rehash() -> None:
    weak = PasswordHasher(time_cost=1, memory_cost=8192).hash(PASSWORD)

    assert verify_password(weak, PASSWORD)
    assert needs_rehash(weak)


# rules for new passwords (decision 9)


@pytest.mark.parametrize(
    "password",
    [PASSWORD, "Twelve chars", "ünïcödé passwörd", (PASSWORD + " ") * 4 + "x" * 12],
)
def test_good_passwords_pass(password: str) -> None:
    check_new_password(password, "jordan@uni.ca")


EMAIL = "jordan.lee@university.ca"


@pytest.mark.parametrize(
    "password, email, code",
    [
        ("elevenchars", EMAIL, "password_too_short"),
        ("x" * 129, EMAIL, "password_too_long"),
        ("Password1234", EMAIL, "password_too_common"),
        ("aaaaaaaaaaaaaaa", EMAIL, "password_too_common"),
        ("abababababab", EMAIL, "password_too_common"),
        ("jordan.lee@university.ca", EMAIL, "password_is_email"),
        ("jordanleebiz", "jordanleebiz@uni.ca", "password_is_email"),
    ],
)
def test_bad_passwords_are_refused(password: str, email: str, code: str) -> None:
    with pytest.raises(ApiError) as caught:
        check_new_password(password, email)

    assert caught.value.status == 422
    assert caught.value.code == code
