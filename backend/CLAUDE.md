# Backend conventions

Python, `uv`, FastAPI, LangGraph. Agent logic is LangGraph only.

- `app/`: FastAPI app and agent graph.
- `tests/`: tests.
- `evals/`: eval script, run with `uv run python -m evals.run` (step 6).
- `docs_seed/`: source PDF and DOCX files. Facts in `docs/shop-facts.md`.
- Commit `uv.lock`.
- Read `docs/behaviour.md` before changing tools or the graph, and `docs/retrieval.md` before changing ingestion.

## Commands

Run in `backend/`, inside `nix develop`.

- `uv sync`: install dependencies.
- `uv run uvicorn app.main:app --reload`: API on http://localhost:8000.
- `uv run pytest`: tests.
- `uv run --env-file .env python -m app.seed`: create the schema and reset the demo orders. Deletes all orders first.
- `uv run --env-file .env --group ingest python -m app.ingest`: replace the document chunks. Laptop only.
- The health endpoint works without a `.env`. Search, seeding and ingestion need `DATABASE_URL`: copy `.env.example` to `.env` and add `--env-file .env` after `uv run`. Without it, the retrieval tests are skipped.
