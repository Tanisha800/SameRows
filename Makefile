# SameRows developer commands. Run `make` to list them.
.DEFAULT_GOAL := help

.PHONY: help env up down test pairs

help: ## List available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-8s %s\n",$$1,$$2}'

env: ## Create .env from .env.example (never overwrites an existing .env)
	@if [ -f .env ]; then echo ".env already exists - left untouched"; else cp .env.example .env && echo "created .env"; fi

up: ## Start Postgres and wait until it is healthy
	docker compose up -d --wait

down: ## Stop Postgres (data is kept)
	docker compose down

test: ## Run all tests (needs `make up`)
	uv run pytest

pairs: ## Score the checker on the query pairs (needs `make up`)
	uv run python benchmarks/run_pairs.py
