from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from app.providers.base import ChatResult, ProviderError
from app.schemas import ChatRequest


class StubProvider:
    def __init__(self, name: str, *, result: ChatResult | None = None, error: Exception | None = None):
        self.name = name
        self._result = result
        self._error = error

    async def is_available(self) -> bool:
        return self._error is None

    async def list_models(self) -> list[str]:
        return [self._result.model] if self._result else []

    async def chat(self, request):
        if self._error:
            raise self._error
        assert self._result is not None
        return self._result


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env="test",
        allowed_origins="http://localhost:3000",
        ai_default_provider="gemini",
        ai_provider_order="gemini,nvidia,ollama",
        max_input_chars=100,
        rate_limit_requests=100,
        rate_limit_window_seconds=60,
        workspace_access_token="test-workspace-token",
    )


def test_multimodal_nvidia_fields_are_validated() -> None:
    request = ChatRequest(
        message="What is in this image?",
        provider="nvidia",
        image_url="https://assets.example.com/example.jpg",
        reasoning_budget=16384,
        max_tokens=65536,
        top_p=0.95,
    )
    assert str(request.image_url) == "https://assets.example.com/example.jpg"
    assert request.reasoning_budget == 16384
    assert request.top_p == 0.95


def test_image_data_urls_allow_safe_types_and_reject_unsafe_types() -> None:
    request = ChatRequest(message="Describe it", image_url="data:image/png;base64,iVBORw0KGgo=")
    assert request.image_url == "data:image/png;base64,iVBORw0KGgo="

    with pytest.raises(ValueError, match="JPEG, PNG, or WebP"):
        ChatRequest(message="Describe it", image_url="data:image/svg+xml;base64,PHN2Zy8+")

    with pytest.raises(ValueError, match="does not match"):
        ChatRequest(message="Describe it", image_url="data:image/png;base64,aGVsbG8=")


@pytest.mark.anyio
async def test_health(settings: Settings) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.anyio
async def test_database_health_returns_503_when_database_is_not_configured(settings: Settings) -> None:
    settings.database_url = ""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        response = await client.get("/health/database")
    assert response.status_code == 503
    assert response.json() == {
        "error": {"code": "DATABASE_UNAVAILABLE", "message": "Database is not configured"},
    }


@pytest.mark.anyio
async def test_logout_expires_the_http_only_session_cookie(settings: Settings) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        response = await client.post("/api/auth/logout")
    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert "aritioz_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("payload", "expected_status"),
    [
        ({"message": ""}, 422),
        ({"message": "x" * 101}, 422),
        ({"message": "hello", "temperature": 3}, 422),
        ({"message": "hello", "max_tokens": 0}, 422),
    ],
)
async def test_chat_validates_requests(settings: Settings, payload: dict, expected_status: int) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        response = await client.post("/api/chat", json=payload)
    assert response.status_code == expected_status


@pytest.mark.anyio
async def test_workspace_is_disabled_in_production(tmp_path) -> None:
    settings = Settings(app_env="production", workspace_root=str(tmp_path), allowed_origins="http://localhost:3000")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/workspace/status")
    assert response.json() == {"enabled": False, "root_name": None}


@pytest.mark.anyio
async def test_workspace_status_issues_an_http_only_local_capability_cookie(settings: Settings, tmp_path) -> None:
    settings.workspace_root = str(tmp_path)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        status_response = await client.get("/api/workspace/status", headers={"Origin": "http://localhost:3000"})
        files_response = await client.get("/api/workspace/files", headers={"Origin": "http://localhost:3000"})
    assert status_response.status_code == 200
    assert "aritioz_workspace_access=" in status_response.headers["set-cookie"]
    assert "HttpOnly" in status_response.headers["set-cookie"]
    assert "SameSite=lax" in status_response.headers["set-cookie"]
    assert files_response.status_code == 200


@pytest.mark.anyio
async def test_workspace_lists_reads_and_saves_only_project_files(settings: Settings, tmp_path) -> None:
    source = tmp_path / "src"
    source.mkdir()
    file_path = source / "main.ts"
    file_path.write_text("const value = 1;", encoding="utf-8")
    (tmp_path / ".env.local").write_text("secret", encoding="utf-8")
    settings.workspace_root = str(tmp_path)
    app = create_app(settings=settings, providers={})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        headers = {"Origin": "http://localhost:3000", "X-Workspace-Token": "test-workspace-token"}
        files = await client.get("/api/workspace/files", headers=headers)
        opened = await client.get("/api/workspace/file", params={"path": "src/main.ts"}, headers=headers)
        saved = await client.put("/api/workspace/file", json={"path": "src/main.ts", "content": "const value = 2;"}, headers=headers)
        traversal = await client.get("/api/workspace/file", params={"path": "../outside.txt"}, headers=headers)
        hidden = await client.get("/api/workspace/file", params={"path": ".env.local"}, headers=headers)
    assert files.json()["files"] == [{"path": "src", "kind": "directory"}]
    assert opened.json()["content"] == "const value = 1;"
    assert saved.json()["saved"] is True
    assert file_path.read_text(encoding="utf-8") == "const value = 2;"
    assert traversal.json().get("content") is None
    assert hidden.json().get("content") is None


@pytest.mark.anyio
async def test_workspace_rejects_unapproved_origins_and_commands(settings: Settings, tmp_path) -> None:
    settings.workspace_root = str(tmp_path)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        rejected_origin = await client.post("/api/workspace/command", json={"command": "rm"}, headers={"Origin": "https://attacker.example"})
        rejected_token = await client.post("/api/workspace/command", json={"command": "rm"}, headers={"Origin": "http://localhost:3000"})
        rejected_command = await client.post("/api/workspace/command", json={"command": "rm"}, headers={"Origin": "http://localhost:3000", "X-Workspace-Token": "test-workspace-token"})
    assert rejected_origin.status_code == 403
    assert rejected_token.status_code == 401
    assert "allowlist" in rejected_command.json()["error"]


@pytest.mark.anyio
async def test_api_security_headers(settings: Settings) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        response = await client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


@pytest.mark.anyio
async def test_rejects_unsupported_provider(settings: Settings) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers={})),
        base_url="http://test",
    ) as client:
        response = await client.post("/api/chat", json={"message": "hello", "provider": "unknown"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "UNSUPPORTED_PROVIDER"


@pytest.mark.anyio
async def test_rejects_image_for_provider_without_image_support(settings: Settings) -> None:
    providers = {
        "gemini": StubProvider("gemini", result=ChatResult("gemini", "configured", "text-only answer")),
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers=providers)),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/api/chat",
            json={
                "message": "Describe it",
                "provider": "gemini",
                "image_url": "data:image/png;base64,iVBORw0KGgo=",
            },
        )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "UNSUPPORTED_INPUT"


@pytest.mark.anyio
async def test_auto_provider_falls_back_on_temporary_failure(settings: Settings) -> None:
    providers = {
        "gemini": StubProvider("gemini", error=ProviderError("temporary secret detail", retryable=True)),
        "nvidia": StubProvider("nvidia", result=ChatResult("nvidia", "nemotron", "fallback answer")),
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers=providers)),
        base_url="http://test",
    ) as client:
        response = await client.post("/api/chat", json={"message": "hello"})
    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "provider": "nvidia",
        "model": "nemotron",
        "response": "fallback answer",
    }


@pytest.mark.anyio
async def test_provider_unavailable_error_hides_secrets(settings: Settings) -> None:
    providers = {
        "gemini": StubProvider("gemini", error=ProviderError("key=super-secret https://internal", retryable=True)),
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers=providers)),
        base_url="http://test",
    ) as client:
        response = await client.post("/api/chat", json={"message": "hello"})
    body = json.dumps(response.json())
    assert response.status_code == 503
    assert "super-secret" not in body
    assert "internal" not in body
    assert response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"


@pytest.mark.anyio
async def test_models_only_returns_available_models(settings: Settings) -> None:
    providers = {
        "gemini": StubProvider("gemini", result=ChatResult("gemini", "gemini-configured", "ok")),
        "ollama": StubProvider("ollama", error=ProviderError("offline", retryable=True)),
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings=settings, providers=providers)),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/models")
    assert response.status_code == 200
    assert response.json() == {"providers": [{"provider": "gemini", "models": ["gemini-configured"]}]}
