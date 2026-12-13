.PHONY: up down download load profile golden eval check

up:        ; docker compose up -d
down:      ; docker compose down
download:  ; uv run python -m ingest.download
load:      ; uv run python -m ingest.load_postgres
profile:   ; uv run python -m ingest.profile_codes
golden:    ; uv run python -m evals.golden_build
eval:      ; uv run python -m evals.run_suite
check:
	uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports && uv run pytest -q
