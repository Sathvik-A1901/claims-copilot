.PHONY: up down download load profile golden eval check review mcp

up:        ; docker compose up -d
down:      ; docker compose down
download:  ; uv run python -m ingest.download
load:      ; uv run python -m ingest.load_postgres
profile:   ; uv run python -m ingest.profile_codes
golden:    ; uv run python -m evals.golden_build
eval:      ; uv run python -m evals.run_suite
mcp:       ; uv run python -m mcp_server.server
review:    ; uv run uvicorn review_ui.app:app --reload --port 8000
check:
	uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports && uv run pytest -q
