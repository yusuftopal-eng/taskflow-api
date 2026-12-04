def test_register_login_and_me(client, make_user):
    headers = make_user("Ada")
    r = client.get("/api/v1/auth/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["full_name"] == "Ada"


def test_duplicate_email_is_rejected(client):
    body = {"email": "a@example.com", "full_name": "Al", "password": "secret123"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    body["email"] = "A@Example.com"
    assert client.post("/api/v1/auth/register", json=body).status_code == 409


def test_weak_password_is_rejected(client):
    r = client.post("/api/v1/auth/register", json={"email": "b@example.com", "full_name": "B", "password": "12345678"})
    assert r.status_code == 422


def test_wrong_password(client, make_user):
    make_user()
    r = client.post("/api/v1/auth/login", json={"email": "user1@example.com", "password": "nope12345"})
    assert r.status_code == 401


def test_requires_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_refresh_flow_and_token_types(client, make_user):
    make_user()
    tokens = client.post("/api/v1/auth/login", json={"email": "user1@example.com", "password": "secret123"}).json()
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    # An access token cannot be used as a refresh token.
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]}).status_code == 401


def test_logout_everywhere_revokes_tokens(client, make_user):
    headers = make_user()
    assert client.post("/api/v1/auth/logout-all", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_default_secret_rejected_in_production() -> None:
    import pytest
    from pydantic import ValidationError

    from taskflow.config import Settings

    with pytest.raises(ValidationError):
        Settings(environment="production")
    assert Settings(environment="production", jwt_secret="x" * 40).environment == "production"
