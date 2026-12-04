from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app.auth import _hash_password
from app.config import Settings
from app.db import get_db
from app.main import create_app
from app.models import User


class _Result:
    def __init__(self, user: User | None):
        self.user = user

    def scalar_one_or_none(self) -> User | None:
        return self.user


class FakeAuthDatabase:
    def __init__(self, users: dict[str, User] | None = None, error: Exception | None = None):
        self.users = users or {}
        self.error = error

    async def execute(self, statement):
        if self.error:
            raise self.error
        email = statement.compile().params.get("email_1")
        return _Result(self.users.get(email))

    def add(self, value) -> None:
        if isinstance(value, User):
            value.id = uuid.uuid4()
            self.users[value.email] = value

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def refresh(self, _value) -> None:
        return None


def auth_settings() -> Settings:
    return Settings(
        app_env="test",
        allowed_origins="http://test",
        jwt_secret="test-only-jwt-secret",
        database_url="postgresql+asyncpg://unused",
        redis_enabled=False,
    )


def auth_client(database: FakeAuthDatabase):
    app = create_app(settings=auth_settings(), providers={})

    async def override_db():
        yield database

    app.dependency_overrides[get_db] = override_db
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.anyio
async def test_login_success_sets_an_http_only_session_cookie() -> None:
    user = User(id=uuid.uuid4(), auth_user_id=uuid.uuid4(), email="member@example.com", display_name="Member", password_hash=_hash_password("correct-password"))
    async with auth_client(FakeAuthDatabase({user.email: user})) as client:
        response = await client.post("/api/auth/login", json={"email": user.email, "password": "correct-password"})
    assert response.status_code == 200
    assert response.json()["user"]["email"] == user.email
    assert "aritioz_session=" in response.headers["set-cookie"]
    assert "HttpOnly" in response.headers["set-cookie"]


@pytest.mark.anyio
async def test_login_with_an_invalid_password_returns_401() -> None:
    user = User(id=uuid.uuid4(), auth_user_id=uuid.uuid4(), email="member@example.com", password_hash=_hash_password("correct-password"))
    async with auth_client(FakeAuthDatabase({user.email: user})) as client:
        response = await client.post("/api/auth/login", json={"email": user.email, "password": "wrong-password"})
    assert response.status_code == 401


@pytest.mark.anyio
async def test_registration_creates_an_authenticated_session() -> None:
    async with auth_client(FakeAuthDatabase()) as client:
        response = await client.post("/api/auth/signup", json={"name": "New Member", "email": "new@example.com", "password": "correct-password"})
    assert response.status_code == 201
    assert response.json()["user"]["email"] == "new@example.com"
    assert "aritioz_session=" in response.headers["set-cookie"]


@pytest.mark.anyio
async def test_duplicate_registration_returns_409() -> None:
    user = User(id=uuid.uuid4(), auth_user_id=uuid.uuid4(), email="member@example.com", password_hash=_hash_password("correct-password"))
    async with auth_client(FakeAuthDatabase({user.email: user})) as client:
        response = await client.post("/api/auth/signup", json={"name": "Member", "email": user.email, "password": "correct-password"})
    assert response.status_code == 409


@pytest.mark.anyio
async def test_database_failures_return_503_not_a_generic_500() -> None:
    database_error = OperationalError("SELECT users", {}, ConnectionRefusedError("database unavailable"))
    async with auth_client(FakeAuthDatabase(error=database_error)) as client:
        response = await client.post("/api/auth/login", json={"email": "member@example.com", "password": "password"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"


def test_database_error_detection_unwraps_middleware_exception_groups() -> None:
    from app.main import is_database_error

    database_error = OperationalError("SELECT users", {}, ConnectionRefusedError("database unavailable"))
    assert is_database_error(ExceptionGroup("middleware failure", [database_error]))
    assert is_database_error(ConnectionRefusedError("database unavailable"))
