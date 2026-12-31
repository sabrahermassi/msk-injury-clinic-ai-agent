"""The limits (#235), counted in the test database with a clock the test moves. No Ollama."""

import contextvars
import os
import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import partial

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.ask_notes import guard
from app.ask_notes.setup_db import setup_db
from app.core import accounts, rate_limits
from app.core.db import connect

count, give_back = rate_limits.count, rate_limits.give_back  # read before conftest turns counting off

pytestmark = [
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (use --env-file .env.test, see docs/setup.md)"),
    pytest.mark.usefixtures("counting"),
]

ALL = [rate_limits.QUESTIONS, rate_limits.SUMMARIES, rate_limits.GUARD_CHECKS, rate_limits.NOTES, rate_limits.UPLOADS,
       rate_limits.PASSWORDS_BY_EMAIL, rate_limits.PASSWORDS_BY_ADDRESS, rate_limits.LINKS]
client = TestClient(app, base_url="http://localhost")


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    setup_db()


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(timezone.utc)

    def forward(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(rate_limits, "database_time", lambda conn: fake.now)
    return fake


@pytest.fixture
def counting(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The real counting, on an empty counts table."""
    monkeypatch.setattr(rate_limits, "count", count)
    monkeypatch.setattr(rate_limits, "give_back", give_back)
    empty()
    yield
    empty()


def empty() -> None:
    with connect(with_vectors=False) as conn:
        conn.execute("DELETE FROM rate_events")


def rows() -> list[tuple[str | None, str | None, str]]:
    with connect(with_vectors=False) as conn:
        return conn.execute("SELECT user_id, key_hmac, kind FROM rate_events ORDER BY id").fetchall()


def take(limit: rate_limits.Limit, user_id: str = "one") -> None:
    rate_limits.count(rate_limits.of_user(limit, user_id))


@pytest.mark.parametrize("limit", ALL, ids=lambda limit: limit.kind)
def test_the_last_allowed_one_passes_the_next_is_refused_and_it_opens_again(limit: rate_limits.Limit, clock: Clock) -> None:
    most, seconds = limit.windows[0]
    take(limit)
    clock.forward(10)
    for _ in range(most - 1):
        take(limit)
    with pytest.raises(rate_limits.RateLimited) as refused:
        take(limit)
    assert refused.value.retry_after == seconds - 10  # until the oldest counted one leaves the window
    assert f"{most} {limit.what}" in refused.value.message and "Try again in" in refused.value.message
    assert len(rows()) == most  # a refused try is not counted
    take(limit, "two")  # another user is not slowed
    clock.forward(seconds - 10)
    take(limit)


def test_the_daily_limit_holds_after_the_short_one_opens(clock: Clock) -> None:
    for _ in range(10):
        for _ in range(20):
            take(rate_limits.QUESTIONS)
        clock.forward(5 * 60)
    with pytest.raises(rate_limits.RateLimited) as refused:
        take(rate_limits.QUESTIONS)
    assert "200 questions in 24 hours" in refused.value.message and refused.value.retry_after == 24 * 3600 - 50 * 60


def test_a_setting_changes_a_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_QUESTIONS", "1,100")
    take(rate_limits.QUESTIONS)
    with pytest.raises(rate_limits.RateLimited):
        take(rate_limits.QUESTIONS)
    monkeypatch.setenv("RATE_LIMIT_QUESTIONS", "0,100")
    with pytest.raises(rate_limits.RateLimited):
        take(rate_limits.QUESTIONS, "new")


@pytest.mark.parametrize("value", ["5", "a,b", "-1,5"])
def test_a_wrong_setting_never_means_no_limit(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_QUESTIONS", value)
    with pytest.raises(ValueError):
        take(rate_limits.QUESTIONS)


def test_two_at_once_cannot_both_take_the_last_place(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_NOTES", "1")
    start = threading.Barrier(6)

    def one() -> bool:
        start.wait()
        try:
            take(rate_limits.NOTES)
        except rate_limits.RateLimited:
            return False
        return True

    with ThreadPoolExecutor(6) as pool:
        assert sorted(pool.map(lambda _: one(), range(6))) == [False] * 5 + [True]


def test_rows_older_than_a_day_are_deleted(clock: Clock) -> None:
    take(rate_limits.NOTES)
    clock.forward(24 * 3600)
    take(rate_limits.UPLOADS)
    assert [row[2] for row in rows()] == ["uploads"]


def test_work_that_fails_is_not_counted() -> None:
    with pytest.raises(RuntimeError):
        with rate_limits.reserved(rate_limits.of_user(rate_limits.NOTES, "one")):
            raise RuntimeError("no model")
    assert rows() == []


# ---------- log in, invite, reset, delete account ----------


@pytest.fixture
def account() -> Iterator[str]:
    email = f"test-{uuid.uuid4()}@example.com"
    accounts.accept_invite(accounts.make_invite(), email, "made-up password")
    yield email
    with connect(with_vectors=False) as conn:
        conn.execute("DELETE FROM users WHERE email = %s", (email,))


def log_in(email: str, password: str, address: str = "1.2.3.4") -> int:
    return client.post("/auth/login", json={"email": email, "password": password},
                       headers={"X-Client-Address": address}).status_code


def test_five_wrong_passwords_block_the_right_one_and_a_reset_clears_the_count(account: str) -> None:
    assert log_in(account, "made-up password") == 200
    assert rows() == []  # a right one is not counted
    assert [log_in(account, "wrong") for _ in range(5)] == [401] * 5
    refused = client.post("/auth/login", json={"email": account.upper(), "password": "made-up password"})
    assert refused.status_code == 429 and int(refused.headers["Retry-After"]) > 0
    assert refused.json()["detail"]["code"] == "rate_limited"
    assert account not in str(rows()) and "1.2.3.4" not in str(rows())  # only an HMAC is stored
    user_id = accounts.user_id_of(account)
    assert user_id is not None
    accounts.reset_password(accounts.make_reset(user_id), "another made-up password")
    assert log_in(account, "another made-up password") == 200


def test_an_unknown_email_is_counted_and_answered_the_same() -> None:
    email = f"nobody-{uuid.uuid4()}@example.com"
    assert [log_in(email, "wrong") for _ in range(6)] == [401] * 5 + [429]


def test_one_address_trying_many_emails_is_blocked_and_another_is_not() -> None:
    assert [log_in(f"nobody-{i}@example.com", "wrong") for i in range(21)] == [401] * 20 + [429]
    assert log_in("nobody-99@example.com", "wrong", address="5.6.7.8") == 401


def test_invite_and_reset_link_tries_count_together() -> None:
    body = {"code": "made-up", "password": "made-up password"}
    codes = [client.post("/auth/reset", json=body).status_code for _ in range(10)]
    codes += [client.post("/auth/invite", json={**body, "email": "a@example.com"}).status_code for _ in range(10)]
    assert codes == [400] * 20
    assert client.post("/auth/reset", json=body).status_code == 429


def test_wrong_passwords_at_delete_account_count(account: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.auth_router import current_user

    user_id = accounts.user_id_of(account)
    assert user_id is not None
    monkeypatch.setitem(app.dependency_overrides, current_user, lambda: accounts.User(user_id, account))
    codes = [client.post("/account/delete", json={"password": "wrong"}).status_code for _ in range(6)]
    assert codes == [403] * 5 + [429]
    assert log_in(account, "made-up password") == 429


# ---------- the emergency guard ----------


@pytest.fixture
def fake_guard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    asked: list[str] = []

    def answer(text: str, model: str) -> str:
        asked.append(text)
        return "safe"

    monkeypatch.setenv("GUARD_MODEL", "fake-guard")
    monkeypatch.setattr(guard, "ask_guard", answer)
    return asked


def check_as(user_id: str, text: str) -> bool | None:
    def run() -> bool | None:
        guard.limit_checks(partial(rate_limits.guard_place, user_id))
        return guard.guard_says_crisis(text)

    return contextvars.copy_context().run(run)


def test_one_user_flooding_the_guard_does_not_stop_the_others(fake_guard: list[str]) -> None:
    flood = [check_as("flooder", f"message {i}") for i in range(45)]
    assert flood == [False] * 40 + [None] * 5  # over the limit, the phrase lists decide alone
    with ThreadPoolExecutor(9) as pool:
        others = list(pool.map(lambda i: check_as(f"user-{i}", f"question {i}"), range(9)))
    assert others == [False] * 9


def test_one_guard_check_at_a_time_per_user(monkeypatch: pytest.MonkeyPatch) -> None:
    inside, leave = threading.Event(), threading.Event()

    def slow(text: str, model: str) -> str:
        inside.set()
        assert leave.wait(5)
        return "safe"

    monkeypatch.setenv("GUARD_MODEL", "fake-guard")
    monkeypatch.setattr(guard, "ask_guard", slow)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(check_as, "one", "first")
        assert inside.wait(5)
        assert check_as("one", "second") is None
        leave.set()
        assert first.result() is False


def test_the_guard_runs_when_the_count_cannot_be_saved(fake_guard: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*wanted: rate_limits.Counted, refuse: bool = True) -> list[int]:
        raise psycopg.OperationalError("down")

    monkeypatch.setattr(rate_limits, "count", down)
    assert check_as("one", "how is my knee") is False


def test_without_a_user_the_guard_is_not_limited(fake_guard: list[str]) -> None:
    assert [guard.guard_says_crisis(f"terminal {i}") for i in range(41)] == [False] * 41
    assert rows() == []


@pytest.mark.parametrize(("name", "value"), [
    ("RATE_LIMIT_QUESTIONS", "50"), ("RATE_LIMIT_GUARD_CHECKS", "many"), ("RATE_LIMIT_PDF_BYTES", "-1")])
def test_a_wrongly_written_setting_is_refused_at_startup(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    rate_limits.check_settings()
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        rate_limits.check_settings()


def test_the_guard_runs_when_its_setting_is_wrong(fake_guard: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rate_limits, "count", count)
    monkeypatch.setenv("RATE_LIMIT_GUARD_CHECKS", "many")
    assert check_as("one", "how is my knee") is False
