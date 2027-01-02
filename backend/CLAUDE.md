# Backend conventions

Python, `uv`, FastAPI, LangGraph. Agent logic is LangGraph only.

- `app/`: FastAPI app and agent graph.
- `app/agent.py`: the graph, the prompt and the chat model. `app/tools.py`: the tools the model can call. `app/refunds.py`: the refund rules and decisions.
- `app/chat.py`: `POST /chat`, the refund decision, the event stream and the rate limit. `app/checkpoints.py`: saves chats in Postgres.
- `app/shops.py`: which shop a request belongs to. `app/db.py`: the app's connection, limited to one shop, and the admin's.
- `app/auth.py`: staff logins, sessions and the role checks. `app/staff.py`: the dashboard endpoints. Put every new one on `shop_router` or `platform_router`, which check the role, and take the shop from `StaffShop`. `app/accounts.py`: the command that creates accounts.
- `app/library_tables.py`: creates and protects the tables of LangGraph and LlamaIndex.
- Every new table needs a `shop_id`, a row-level security policy and a grant to `signoff_app`, in its migration. Add it to `TABLES` in `tests/test_isolation.py`. Queries also filter by shop. The exceptions are `users` and `login_sessions`: the app has no rights on them, only on the functions of migration `0003`. The app finds the shop of a site key with `shop_of_site_key` (migration `0004`).
- `app/documents.py`: upload, list and delete of a shop's documents. An upload is only stored, as `pending`.
- `app/worker.py`: the queue. It parses uploads in a separate process, with `app/ingest.py`, and stores their chunks. Laptop only.
- `app/tracing.py`: optional Langfuse tracing, and what it hides before sending.
- `app/models.py`: our tables. `migrations/`: Alembic migrations for them.
- `app/schemas.py`: the API contract, with the stream and error rules.
- `tests/`: tests. Tests of our tables start their own temporary Postgres. Only the search tests use `DATABASE_URL`.
- `evals/`: the 30 eval cases (`cases.py`) and the script that runs and checks them (`run.py`).
- `docs_seed/`: source PDF and DOCX files. Facts in `docs/shop-facts.md`.
- Commit `uv.lock`.
- Read `docs/behaviour.md` before changing tools or the graph, and `docs/retrieval.md` before changing ingestion.

## Chat widget

- `app/widget.py`: `/widget.js`, the iframe's page `/widget`, and the shop's widget settings. `app/static/`: the script and the page. The chat in the page is `frontend/src/widget.tsx`.
- `app/customers.py`: verifies customer tokens, and encrypts the shops' secrets with `SHOP_SECRETS_KEY`. Never log a token or a secret.
- A chat has a mode (`app/agent.py`): `demo` (no site key), `anonymous` or `customer`. It decides the tools and the order rules in the prompt. The graph is cached per shop and mode, and a tool outside the mode never runs. The customer comes from the token only.
- `../demo/serve.py`: two demo shop sites (see the README).

## Commands

Run in `backend/`, inside `nix develop`.

- `uv sync`: install dependencies.
- `uv run uvicorn app.main:app --reload`: API on http://localhost:8000.
- `uv run pytest`: tests.
- `uv run --env-file .env alembic upgrade head`: create or update our tables. Add `--sql` to print the SQL instead. `alembic downgrade -1` undoes one migration.
- `uv run --env-file .env alembic revision --autogenerate -m "what changed"`: write a migration after changing `app/models.py`. Read it before running it: Alembic misses CHECK constraints and sees a rename as a drop and an add.
- `uv run --env-file .env python -m app.seed`: reset the demo orders. Run the migrations first. Deletes all orders and refund requests.
- `uv run --env-file .env python -m app.accounts EMAIL --shop SHOP_ID` (or `--platform`): create a staff account, or change its password. Asks for the password, so the owner runs it.
- `uv run --env-file .env python -m evals.run`: eval scores, in about two minutes. Seed first. Add `-v` to print every reply. Development database only.
- `uv run --env-file .env --group ingest python -m app.ingest`: replace the chunks of `docs_seed/`. Uploads stay. Laptop only.
- `uv run --env-file .env --group ingest python -m app.worker`: read the uploaded documents, then stop. Laptop only. Needs `ADMIN_DATABASE_URL` and Cloudflare.
- `POST /chat` needs `DATABASE_URL`, the Cloudflare account id and token, and at least one chat provider (see `.env.example`). Create the tables for chats and chunks once per database, after the migrations: `uv run --env-file .env python -m app.library_tables`.
- The health endpoint works without a `.env`. The app and search need `DATABASE_URL` (the limited role `signoff_app`). Migrations, `app.library_tables`, seeding and ingestion need `ADMIN_DATABASE_URL` (the owner of the tables). Search and ingestion also need the Cloudflare account id and token, for embeddings: copy `.env.example` to `.env` and add `--env-file .env` after `uv run`. Without it, the retrieval tests are skipped.
