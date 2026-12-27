# Build plan of steps 3 and 4

For the two builders. The requirements are in `docs/v2/spec.md`, the endpoints and rules in `docs/v2/api.md`. This file only says how to build them. Start after the contract PR (migration `0004`) is merged.

## Who edits what

| Files | Who |
|---|---|
| `app/documents.py`, `app/worker.py` (new), `app/ingest.py`, `app/retrieval.py`, their tests | Step 3 |
| `app/widget.py`, `app/customers.py` (new), `app/static/` (new), `app/shops.py`, `chat.py`, `agent.py`, `tools.py`, `refunds.py`, `config.py`, their tests, `.env.example`, `render.yaml`, `netlify.toml`, `frontend/`, `demo/` (new) | Step 4 |
| `main.py`, `staff.py`, `schemas.py`, `types.ts`, `models.py`, `migrations/`, `test_isolation.py`, `test_auth.py` | Nobody. A change needs a new contract PR |
| `pyproject.toml`, `uv.lock` | Step 3 first (`python-multipart`). Step 4 works with `uv run --with cryptography --with pyjwt`, and adds both after step 3 is merged. If step 4 is ready first, swap |
| `README.md`, `docs/deploy.md`, `backend/CLAUDE.md` | Each its own section |
| Development database and ports | Step 3 first, then step 4 |

## Step 3: uploads and worker

- FastAPI reads the body before it checks the role. So take the raw request, let the role check run first, and count the bytes while parsing. Stop just above 5 MB. Do not trust `Content-Length`.
- Check the content, not only the name: `%PDF-`, a zip with `word/document.xml`, or UTF-8 text.
- `python -m app.worker` empties the queue and stops. It claims the oldest `pending` row with `FOR UPDATE SKIP LOCKED`, sets `claimed_at` and adds 1 to `attempts`. After 15 minutes another run may take over, after 3 attempts the document has `failed`. An unreadable file fails at once. When a service is down, the file stays `pending`.
- Parse and embed without a lock. To store: lock the row, and stop if it is gone or `attempts` has changed. Keep the lock while deleting old chunks with this `upload_id`, adding the new ones and setting `ready`. A delete that waits for the lock then removes the new chunks too.
- Set `upload_id` after embedding, like `shop_id`, so that it is not part of the text.
- `ingest()` deletes all chunks of a shop. Limit it to chunks without `upload_id`.
- `split()` drops text without a heading and never splits a long section. Use the file name as heading, limit the size of a chunk, and embed in batches.
- Parse in a separate process with a time limit, a memory limit and no secrets in its environment.

Test: lists and deletes of another shop (404, nothing changes), a body that is too big without `Content-Length`, an upload without a login, a renamed file, a zip bomb, a delete during ingestion, a late worker that must not overwrite a newer one, and no file names or text in the logs.

## Step 4: widget and customer token

- PyJWT checks the token. Fernet encrypts the shop's secret, with the key in `SHOP_SECRETS_KEY`. Without that key the app still starts, but customer tokens do not work.
- The backend serves `widget.js` and the page of the iframe. The page loads a second Vite entry with a fixed name from Netlify, so `ChatWidget` is used again. That file needs a CORS header in `netlify.toml`.
- The backend's own origin comes from Render's `RENDER_EXTERNAL_URL`, or `http://localhost:8000`.
- Netlify's `/api/*` would also show the widget page on the address of the staff pages. Block `/api/widget` and `/api/widget.js` above that rule.
- The prompt names Kettle & Co: use the shop's name. The cache of the graph must know which tools the chat may use.
- The limit of 20 chats per minute is shared by all shops. Add one per shop, so that one shop cannot block the others.
- The customer comes from the token, never from the model.

Test: a token with the wrong shop, the wrong secret, `alg: none`, no `exp`, too long a life, or an old secret after a rotation. A tool the chat does not have, called by the model anyway. `frame-ancestors` is exact, and `'none'` without domains. A `postMessage` from the wrong origin or window. The secret is encrypted in the database, shown once, and in no log or trace.
