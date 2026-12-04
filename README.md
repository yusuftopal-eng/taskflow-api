# Taskflow API

[![CI](https://github.com/yusuftopal-eng/taskflow-api/actions/workflows/ci.yml/badge.svg)](https://github.com/yusuftopal-eng/taskflow-api/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.13-blue)
![FastAPI](https://img.shields.io/badge/framework-FastAPI-009688)
![License](https://img.shields.io/badge/license-MIT-green)

A production-style REST API for team task management, built with **FastAPI**, **SQLAlchemy 2**, **PostgreSQL** and **Alembic**.
Teams work in workspaces with role-based access, organise work into projects, track tasks with filters and sorting,
discuss them in comments, and every change lands in an audit log.

![Swagger UI](docs/swagger.png)

## Features

- **Auth**: registration, login, short-lived access tokens + refresh tokens (JWT), *log out everywhere* via token versioning, Argon2 password hashing.
- **Workspaces & RBAC**: `viewer < member < admin < owner`. Only owners can grant admin/owner; a workspace can never lose its last owner.
- **No existence leaks**: non-members get `404`, not `403`, for workspaces, projects and tasks they cannot see.
- **Projects**: CRUD, archive, live stats (counts per status, overdue, completion rate).
- **Tasks**: status, priority, due date, labels, assignee (must be a workspace member). Members can delete only their own tasks.
- **Querying**: filter by status/priority (multi), assignee (or `none`), label, full-text `q`, `due_before`, `overdue`; sort by created/updated/due/priority; stable pagination with total count. All filtering happens in SQL.
- **Audit trail**: field-level diffs (`{"status": {"from": "todo", "to": "done"}}`) for every change, readable by workspace members.
- **Ops**: Alembic migrations (checked in CI to match the models), Docker image running as a non-root user, health check that touches the database, request IDs on every response, refuses to start in production with the default JWT secret.

## Tech stack

| Layer | Choice |
|---|---|
| Web | FastAPI, Pydantic v2 |
| Data | SQLAlchemy 2 (typed ORM), PostgreSQL 16, Alembic |
| Security | PyJWT, argon2-cffi |
| Quality | pytest (29 tests, ~94% coverage), Ruff, mypy `--strict` |
| Delivery | Docker, docker compose, GitHub Actions |

## Quick start

### Docker

```bash
docker compose up --build
# API:     http://localhost:8000
# Swagger: http://localhost:8000/docs
```

### Local

Requires Python 3.13, [uv](https://docs.astral.sh/uv/) and a PostgreSQL database.

```bash
cp .env.example .env          # adjust TASKFLOW_DATABASE_URL
uv sync
uv run alembic upgrade head
uv run python scripts/seed_demo.py   # optional: ada@example.com / demo1234
uv run uvicorn taskflow.main:app --reload
```

## Example

```bash
# Log in
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/login \
  -H 'content-type: application/json' \
  -d '{"email":"ada@example.com","password":"demo1234"}' | jq -r .access_token)

# Overdue high-priority tasks, most urgent first
curl -s "localhost:8000/api/v1/projects/$PROJECT_ID/tasks?overdue=true&priority=high&priority=urgent&sort=priority" \
  -H "authorization: Bearer $TOKEN"
```

## API overview

| Method | Path | Min. role |
|---|---|---|
| `POST` | `/api/v1/auth/register`, `/login`, `/refresh`, `/logout-all` | – |
| `GET` | `/api/v1/auth/me` | – |
| `GET/POST` | `/api/v1/workspaces` | – |
| `PATCH/DELETE` | `/api/v1/workspaces/{id}` | admin / owner |
| `GET/POST/PATCH/DELETE` | `/api/v1/workspaces/{id}/members[/{user_id}]` | viewer / admin |
| `GET` | `/api/v1/workspaces/{id}/activity` | viewer |
| `GET/POST` | `/api/v1/workspaces/{id}/projects` | viewer / admin |
| `GET/PATCH/DELETE` | `/api/v1/projects/{id}`, `GET .../stats` | viewer / admin |
| `GET/POST` | `/api/v1/projects/{id}/tasks` | viewer / member |
| `GET/PATCH/DELETE` | `/api/v1/tasks/{id}` | viewer / member |
| `GET/POST` | `/api/v1/tasks/{id}/comments` | viewer / member |

Full schema: `/docs` (Swagger) or `/openapi.json`.

## Project layout

```
src/taskflow/
  main.py          app factory, middleware, routers
  config.py        settings from TASKFLOW_* env vars
  models.py        SQLAlchemy models
  schemas.py       Pydantic request/response models
  permissions.py   role hierarchy and rules
  security.py      password hashing, JWT
  deps.py          auth + access-control dependencies
  activity.py      audit log helpers
  routers/         auth, workspaces, projects, tasks
migrations/        Alembic revisions
tests/             API tests (SQLite by default, PostgreSQL in CI)
```

## Development

```bash
make check        # ruff + mypy + pytest
# tests run on in-memory SQLite by default; to use PostgreSQL, give them their own database
# (the test suite drops and recreates every table):
TEST_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/taskflow_test uv run pytest
uv run alembic revision --autogenerate -m "describe change"
```

## Design notes

- **Sync SQLAlchemy** keeps the code simple; FastAPI runs sync endpoints in a thread pool, which is plenty for a CRUD API. Switching to async would be a contained change in `db.py` and the routers.
- **Token revocation** without a blocklist: each user has a `token_version` embedded in every token. `logout-all` increments it, so all existing tokens fail on the next request.
- **Enums are stored as strings** (non-native) so adding a status needs no `ALTER TYPE` migration.

---

## Türkçe özet

Ekipler için görev yönetimi REST API'si. Çalışma alanları, rol tabanlı yetki (viewer/member/admin/owner), projeler, görevler, yorumlar ve değişiklik geçmişi (audit log) içerir.
JWT ile giriş ve yenileme, "tüm cihazlardan çıkış", SQL tarafında filtreleme/sıralama/sayfalama, Alembic migration'ları, Docker ve GitHub Actions CI hazır.
Çalıştırmak için: `docker compose up --build` → `http://localhost:8000/docs`.

## License

MIT
