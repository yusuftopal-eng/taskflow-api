.PHONY: install dev test lint typecheck migrate seed check

install:
	uv sync

dev:
	uv run uvicorn taskflow.main:app --reload

migrate:
	uv run alembic upgrade head

seed:
	uv run python scripts/seed_demo.py

test:
	uv run pytest

lint:
	uv run ruff check . && uv run ruff format --check .

typecheck:
	uv run mypy src

check: lint typecheck test
