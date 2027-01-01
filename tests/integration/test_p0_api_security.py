"""P0 exposure fix: shared-token auth, cross-origin mutation guard, CORS allowlist."""

import pytest
from fastapi.testclient import TestClient

from src.backend.core.security import DEFAULT_CORS_ORIGINS, parse_cors_origins
from src.backend.main import app

client = TestClient(app, raise_server_exceptions=False)
TOKEN = "test-token-not-a-real-secret"


@pytest.fixture(autouse=True)
def clean_security_env(monkeypatch):
    monkeypatch.delenv("TV_PIRATA_API_TOKEN", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)


def test_parse_cors_origins_defaults_to_loopback():
    assert parse_cors_origins("") == list(DEFAULT_CORS_ORIGINS)
    assert all("127.0.0.1" in origin or "localhost" in origin for origin in DEFAULT_CORS_ORIGINS)


def test_parse_cors_origins_accepts_comma_and_json():
    assert parse_cors_origins("http://a.example, http://b.example/") == [
        "http://a.example",
        "http://b.example",
    ]
    assert parse_cors_origins('["http://a.example"]') == ["http://a.example"]


def test_health_stays_public_with_token_configured(monkeypatch):
    monkeypatch.setenv("TV_PIRATA_API_TOKEN", TOKEN)
    assert client.get("/api/health").status_code == 200


def test_api_and_docs_require_token_when_configured(monkeypatch):
    monkeypatch.setenv("TV_PIRATA_API_TOKEN", TOKEN)
    assert client.get("/api/collections/tags").status_code == 401
    assert client.post("/api/collections/tags", json={}).status_code == 401
    assert client.get("/openapi.json").status_code == 401
    assert client.get("/docs").status_code == 401


def test_wrong_token_is_rejected(monkeypatch):
    monkeypatch.setenv("TV_PIRATA_API_TOKEN", TOKEN)
    response = client.get(
        "/api/collections/tags", headers={"Authorization": "Bearer wrong-token"}
    )
    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"


def test_bearer_and_header_tokens_are_accepted(monkeypatch):
    monkeypatch.setenv("TV_PIRATA_API_TOKEN", TOKEN)
    # 404/422 prove the request passed the guard and reached routing/validation.
    assert (
        client.get(
            "/api/does-not-exist", headers={"Authorization": f"Bearer {TOKEN}"}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/collections/tags", json={}, headers={"X-API-Token": TOKEN}
        ).status_code
        == 422
    )


def test_cross_origin_mutation_is_rejected_without_token():
    response = client.post(
        "/api/collections/tags",
        json={"name": "x", "color": "#fff"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_allowlisted_origin_mutation_passes_guard():
    response = client.post(
        "/api/collections/tags",
        json={},
        headers={"Origin": "http://127.0.0.1:8005"},
    )
    assert response.status_code == 422  # reached validation, not the guard


def test_cors_preflight_does_not_reflect_arbitrary_origin():
    response = client.options(
        "/api/collections/tags",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.headers.get("access-control-allow-origin") != "https://evil.example"
    assert response.headers.get("access-control-allow-credentials") != "true"


def test_cors_preflight_allows_loopback_origin_without_credentials():
    response = client.options(
        "/api/collections/tags",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"
    assert response.headers.get("access-control-allow-credentials") != "true"
