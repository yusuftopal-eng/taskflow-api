import os
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from taskflow.db import Base, get_db
from taskflow.main import create_app

# Run against PostgreSQL in CI by setting TEST_DATABASE_URL; SQLite in-memory otherwise.
TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "sqlite://")


@pytest.fixture
def engine() -> Iterator:
    kwargs: dict = {}
    if TEST_DB_URL.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}, "poolclass": StaticPool}
    eng = create_engine(TEST_DB_URL, **kwargs)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def client(engine) -> Iterator[TestClient]:
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override() -> Iterator[Session]:
        with factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        yield c


Headers = dict[str, str]


@pytest.fixture
def make_user(client: TestClient) -> Callable[..., Headers]:
    counter = {"n": 0}

    def _make(name: str | None = None) -> Headers:
        counter["n"] += 1
        email = f"user{counter['n']}@example.com"
        r = client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": name or f"User {counter['n']}", "password": "secret123"},
        )
        assert r.status_code == 201, r.text
        tokens = client.post("/api/v1/auth/login", json={"email": email, "password": "secret123"}).json()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        headers["X-Email"] = email  # convenience for tests; ignored by the API
        headers["X-User-Id"] = r.json()["id"]
        return headers

    return _make


@pytest.fixture
def workspace(client: TestClient, make_user) -> dict:
    owner = make_user("Owner")
    ws = client.post("/api/v1/workspaces", json={"name": "Acme"}, headers=owner).json()
    project = client.post(f"/api/v1/workspaces/{ws['id']}/projects", json={"name": "Website"}, headers=owner).json()
    return {"owner": owner, "ws": ws, "project": project}


@pytest.fixture
def add_member(client: TestClient, make_user, workspace) -> Callable[[str], Headers]:
    def _add(role: str) -> Headers:
        user = make_user(role.title())
        r = client.post(
            f"/api/v1/workspaces/{workspace['ws']['id']}/members",
            json={"email": user["X-Email"], "role": role},
            headers=workspace["owner"],
        )
        assert r.status_code == 201, r.text
        return user

    return _add
