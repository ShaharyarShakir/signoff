# Status

## Current step

Steps 0, 1, 2, deployment rules and parallel setup: merged.

API and database contract (before steps 3 and 5): PR open for review from `api-and-db-contract`. Next: steps 3 and 5, in parallel.

## Decisions

- Step 0 changed no requirement. Sections moved as written.
- `SPEC.md` was never tracked, so deleting it is not in this PR's diff. It was deleted from the working copy.
- Nix section lives in `docs/steps.md` (step 1 needs it). Layout lives in `AGENTS.md`, backend and frontend contents in each folder's `CLAUDE.md`.
- "Done" section lives in `docs/deploy.md`. Stretch (step 8) lives in `docs/steps.md`.
- Commits carry no AI attribution trailer, as the rules require.
- Parallel work: the advisor has no shell. Bash would let it change files, and Claude Code ignores a subagent's permission mode when the main session bypasses permissions.
- Step 1: Python 3.14, because every heavy library planned for later steps ships wheels for it.
- Step 1: routes are defined in code (`frontend/src/router.tsx`), not generated from files. There are only a few screens.
- Step 1: LangGraph and the other later libraries are added in the step that first uses them.
- Step 1: `nix develop` sets `core.hooksPath` to `.githooks`, so the hooks are active after the first `nix develop` in a clone.
- Deployment: the Neon MCP server is limited to one project, read-only, with secrets hidden. All three limits are in its URL, so the sign-in page cannot loosen them.

- Step 2: peak memory is 354 MB with only the model and LlamaIndex loaded, but 417 and 424 MB (two runs, 20 queries each) with FastAPI, uvicorn, LangGraph and its Postgres checkpointer in the same process. That is over the 400 MB limit. Measured on the laptop, not on Render.
- Embeddings: the owner chose to switch to Cloudflare Workers AI (same model, 384 dimensions) in step 7. Until then `fastembed` runs locally. Documents and questions must use the same service, so ingest again after the switch.
- Step 2: checked against a Neon development branch: 5 orders, 9 chunks, 8 of 8 retrieval queries return the right chunk in the top 3.
- Step 2: `fastembed` is wrapped in a small LlamaIndex embedding class, because LlamaIndex's own adapter does not support Python 3.13 or later.
- Step 2: hybrid search merges vector and full-text ranks with reciprocal rank fusion, in `app/retrieval.py`.
- Contract: SQLAlchemy ORM and Alembic, chosen by the owner. SQLAlchemy stays on 2.0, because LlamaIndex does not support 2.1. Alembic is a dev dependency, so the app does not load it.
- Contract: the browser makes a random `session_id` per page load. It is also the LangGraph `thread_id`. A reload starts a new conversation.
- Contract: one pending refund request per session, not per order. Otherwise a visitor who leaves would block order 1001 for everyone.
- Contract: a decision streams its reply in the same format as `/chat`. There is no endpoint to list refund requests, because the stream already carries them.
- Worktrees: Worktrunk replaces raw `git worktree` commands. Removing the step 2 worktree with git probably deleted the only `backend/.env`.

## Open questions

- The owner has to create `backend/.env` in the main checkout again, with the Neon development branch's `DATABASE_URL`.
- The Neon development branch still has the old `orders` table. Drop it once, then run the migration and the seed (commands in the contract PR).

- The owner still has to add and sign in to the Netlify, Render and Neon MCP servers (`docs/deploy.md`).
- Neon's docs advise against connecting its MCP server to a production database, even read-only. Accept this for demo data, or leave the Neon server out?

- `nixos-unstable` has pnpm 12.9.0, but the latest release is 12.30.1. `uv` is current (0.14.0). Add an overlay for pnpm, or wait for nixpkgs?
- GitHub branch protection for `main` (require a PR) is for the owner to turn on.

- The first commit already exists and is not empty (it adds `README.md`). Accepted as is.
