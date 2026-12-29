"""/health and /ready: each part that is down is named, one at a time, and the answer is kept for 10 s."""

from types import SimpleNamespace
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.core import health, llm
from app.core.migrate import read_migrations

client = TestClient(app, base_url="http://localhost")
MODELS = {"LLM_MODEL": "chat:4b", "EMBED_MODEL": "embed", "GUARD_MODEL": "guard:8b"}
INSTALLED = {"chat:4b", "embed:latest", "guard:8b"}


class FakeDatabase:
    """Answers the two queries of the check. `applied`: the migrations recorded. `alive`: a worker reported."""

    def __init__(self) -> None:
        self.applied = [migration.number for migration in read_migrations()]
        self.alive = True
        self.errors: dict[str, psycopg.Error] = {}

    def __enter__(self) -> "FakeDatabase":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def execute(self, query: str, params: object = None) -> Any:
        for table, error in self.errors.items():
            if table in query:
                raise error
        rows = [(number,) for number in self.applied]
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: (self.alive,))


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> FakeDatabase:
    """Everything up: a test breaks one part."""
    fake = FakeDatabase()
    monkeypatch.setattr(health, "connect", lambda **kwargs: fake)
    monkeypatch.setattr(llm, "installed_models", lambda: set(INSTALLED))
    monkeypatch.setattr(health, "_kept", None)
    for name, model in MODELS.items():
        monkeypatch.setenv(name, model)
    return fake


def not_ready(*failing: str) -> tuple[int, dict[str, Any]]:
    return 503, {"status": "not ready", "failing": list(failing)}


def ready() -> tuple[int, Any]:
    answer = client.get("/ready")
    return answer.status_code, answer.json()


def test_ready_when_every_part_answers(database: FakeDatabase) -> None:
    assert ready() == (200, {"status": "ready"})


def test_the_database_down(database: FakeDatabase, monkeypatch: pytest.MonkeyPatch) -> None:
    def down(**kwargs: object) -> None:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(health, "connect", down)
    assert ready() == not_ready("database")


@pytest.mark.parametrize("table", ["schema_migrations", "worker_reports"])
def test_a_query_that_fails_is_the_database(database: FakeDatabase, table: str) -> None:
    database.errors[table] = psycopg.OperationalError("lost")
    assert ready() == not_ready("database")


def test_a_migration_the_database_lacks(database: FakeDatabase) -> None:
    database.applied = database.applied[:-1]
    assert ready() == not_ready("migrations")


@pytest.mark.parametrize("error", [psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege])
def test_setup_db_not_run(database: FakeDatabase, error: type[psycopg.Error]) -> None:
    database.errors["schema_migrations"] = error("no")
    assert ready() == not_ready("migrations")


def test_no_worker_reported(database: FakeDatabase) -> None:
    database.alive = False
    assert ready() == not_ready("worker")


@pytest.mark.parametrize("error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow"), ConnectionError()])
def test_ollama_not_answering(database: FakeDatabase, monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def down() -> set[str]:
        raise error

    monkeypatch.setattr(llm, "installed_models", down)
    assert ready() == not_ready("ollama")


@pytest.mark.parametrize("missing", sorted(INSTALLED))
def test_a_model_not_installed(database: FakeDatabase, monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    monkeypatch.setattr(llm, "installed_models", lambda: INSTALLED - {missing})
    assert ready() == not_ready("models")


def test_no_guard_model_is_asked_for_when_none_is_set(database: FakeDatabase, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GUARD_MODEL")
    monkeypatch.setattr(llm, "installed_models", lambda: INSTALLED - {"guard:8b"})
    assert ready() == (200, {"status": "ready"})


def test_the_result_is_kept_then_checked_again(database: FakeDatabase, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr("app.core.health.time.monotonic", lambda: now[0])
    assert ready()[0] == 200
    database.alive = False
    now[0] += health.KEPT_S - 0.1
    assert ready()[0] == 200
    now[0] += 0.1
    assert ready() == not_ready("worker")


def test_health_answers_with_the_database_and_the_model_down(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*args: object, **kwargs: object) -> None:
        raise AssertionError("/health must check nothing")

    monkeypatch.setattr(health, "connect", down)
    monkeypatch.setattr(llm, "installed_models", down)
    answer = client.get("/health")
    assert (answer.status_code, answer.json()) == (200, {"status": "ok"})


def test_the_host_check_stays_on() -> None:
    assert TestClient(app, base_url="http://evil.example").get("/ready").status_code == 403


def test_listing_models_adds_the_tag_and_does_not_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    class FakeClient:
        def __init__(self, host: str, timeout: float) -> None:
            seen.append(timeout)

        def list(self) -> SimpleNamespace:
            return SimpleNamespace(models=[SimpleNamespace(model="embed"), SimpleNamespace(model="host:11434/chat:4b")])

    monkeypatch.setattr(llm, "Client", FakeClient)
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")
    assert llm.installed_models() == {"embed:latest", "host:11434/chat:4b"}
    assert seen == [llm.LIST_TIMEOUT_S]
