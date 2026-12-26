# Steps

## Step 0: split the spec

Turn the spec into small files, so a session loads only what it needs. Change no requirement while moving it. Check: every requirement is in exactly one file. Docs needed: none.

## Steps 1 to 7

| Step | Build | Check | Docs needed |
|---|---|---|---|
| 1 | Flake, both folders, health endpoint, blank page | `nix develop` works and the page shows the API is up | Nix section below |
| 2 | Schema, seed data, Docling and LlamaIndex ingestion | A query returns the right chunk. Peak memory is reported | `docs/retrieval.md`, `docs/shop-facts.md` |
| 3 | Chat with streaming and cited answers | Returns question answers with a source | `docs/behaviour.md`, `docs/retrieval.md` |
| 4 | Order lookup and refund with approval | Tests cover every refund rule, wrong email and double approval | `docs/behaviour.md`, `docs/shop-facts.md` |
| 5 | Frontend: chat, sources, approval panel | Full refund flow works in the browser | `docs/behaviour.md` |
| 6 | Eval script and Langfuse | `uv run python -m evals.run` prints the score table. README has the real scores | `docs/evals.md`, `docs/shop-facts.md` |
| 7 | Switch embeddings to Cloudflare Workers AI, ingest again, measure memory. Deploy and README | Live URL passes the refund flow. README has setup, diagram and live URL | `docs/deploy.md`, `docs/evals.md` |

### Which steps can run in parallel

| Step | Parallel? | Why |
|---|---|---|
| 1, 2 | No | Everything else builds on them |
| 3 | With 5 | Backend and frontend files are separate |
| 4 | With 5, not with 3 | It adds tools to the graph that step 3 creates |
| 5 | With 3, then with 4 | It needs only the API shapes to start. Its check needs step 4 merged |
| 6 | With 5, after 4 | The evals need the finished agent. Langfuse changes the graph |
| 7 | No | It changes the live app. The owner chose to do it before step 6 |
| 8 | No | Only after step 7 |

The PR that fixes the API shapes and database schema comes after step 2 and before steps 3 and 5.

## Stretch: MCP (only after step 7)

Step 8: a small MCP server exposing `search_docs` and `lookup_order`, both read-only, with the same access checks. No refund tool. Check: Claude CLI can call both. Docs needed: `docs/behaviour.md`.

## Nix

- `nix develop` provides Python, `uv`, Node LTS, `pnpm` and `psql`.
- Set `UV_PYTHON_DOWNLOADS=never` and `UV_PYTHON` to the Nix Python.
- Put `stdenv.cc.cc.lib` (and `zlib` if needed) in `LD_LIBRARY_PATH`, so prebuilt Python wheels load on NixOS.
- Print `uv --version` and `pnpm --version`. If `nixos-unstable` lags the latest release, say so and ask before adding an overlay.
