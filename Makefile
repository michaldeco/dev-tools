# Development commands; `make` lists them.
.DEFAULT_GOAL := help

.PHONY: help test test-template format lint format-check typecheck validate loc

help: ## Show available commands
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-14s %s\n", $$1, $$2}'

test: ## Run the tests (and the docstring examples)
	uv run pytest

test-template: ## Generate a project from the template, install it and run its make validate (network)
	uv run pytest -m slow

lint: ## Check code with ruff and docstring coverage with interrogate, without changing files
	uv run ruff check src tests
	uv run interrogate src

# --fix-only: plain --fix exits 1 on what it cannot fix (long lines), so make
# would stop before black, which wraps them. `make lint` still reports it.
format: ## Fix what ruff can fix, then format with black
	uv run ruff check --fix-only src tests
	uv run black src tests

format-check: ## Check formatting without changing files
	uv run black --check src tests

typecheck: ## Check types with mypy
	uv run mypy

validate: lint format-check typecheck test ## Everything CI would run

loc: ## Changed code lines on this branch against main (PR size; docs and docstrings don't count)
	uv run pr-size
