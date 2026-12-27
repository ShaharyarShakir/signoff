# signoff: support agent

Name: `signoff`.

A demo support agent for a **fictional** online shop. It answers from the shop's documents with sources, looks up orders, and issues (fake) refunds only after a human approves.

Goal: a deployed v1 in one week that the owner can explain line by line.

## Stack

| Part | Choice |
|---|---|
| Dev environment | Nix flake (NixOS host), `nixos-unstable` |
| Backend | Python, `uv`, FastAPI, LangGraph |
| Frontend | React, TypeScript, Vite, TanStack Router and Query, Tailwind, `pnpm` |
| Database | Neon Postgres with `pgvector` |
| Tables and migrations | SQLAlchemy 2.0 (ORM) and Alembic, for our own tables only |
| Document parsing | Docling: PDF and DOCX to Markdown. Ingestion only |
| Chunking and retrieval | LlamaIndex with the `pgvector` store, hybrid (vector plus full-text) |
| Agent | LangGraph only. Do not use LlamaIndex agents or workflows |
| Embeddings | Cloudflare Workers AI with `@cf/baai/bge-small-en-v1.5` (384 dimensions, `cls` pooling) |
| Chat model | Cloudflare Workers AI, then Groq, then OpenRouter as fallbacks, set by env vars. Must support tool calling |
| Tracing | Langfuse (the app must still run without it) |
| Deploy | Frontend on Netlify, backend on Render |

## Layout

```
flake.nix  flake.lock  .envrc  CLAUDE.md  README.md
backend/   pyproject.toml  uv.lock  alembic.ini  app/  migrations/  tests/  evals/  docs_seed/
frontend/  package.json  pnpm-lock.yaml  src/
```

## Commands

- `nix develop`: dev shell (step 1).
- `uv run python -m evals.run`: prints the eval score table (step 6).
- Folder commands: `backend/CLAUDE.md`, `frontend/CLAUDE.md`.

## Parallel work

Read `docs/parallel.md` before starting a builder.

- The main session runs on Sonnet and coordinates. `advisor` plans and reviews, `builder` implements.
- Ask the advisor before splitting work, for design decisions, when stuck for two attempts, and to review each branch before its PR.
- At most 2 builders at once, only on tasks that don't depend on each other or edit the same files.
- Before parallel work, the owner merges a small PR that fixes the API shapes and database schema.
- One builder at a time owns lockfiles, migrations and shared config.
- Builders branch from the latest `origin/main`. Only the main session updates `STATUS.md`.
- After the owner merges a PR, update the other open branch from `main` and rerun its tests.
- Each PR says what changed, how it was tested and what the owner should understand about it.

## Rules for the coding agent

- Do one step at a time, except for steps marked parallel in `docs/steps.md`. Run its check, show the output, then stop for review.
- Ask when something is unclear. Propose a plan before any big change.
- One git worktree, branch and PR per step, made with Worktrunk: `git fetch`, then `wt switch --create step-N-short-name --base origin/main --no-cd`.
- Remove worktrees with `wt remove <branch>`, never with `git worktree remove` or `--no-hooks`. Git deletes ignored files such as `.env` without a warning. The hook in `.config/wt.toml` stops that.
- No agent may commit on `main`, push to `main` or merge a PR. The owner merges. After a merge, update `main` and remove that worktree.
- Step 1 adds hooks that reject commits on `main` and pushes to it, and deny rules in `.claude/settings.json` for `gh pr merge`. The owner turns on GitHub branch protection for `main` (require a PR).
- No AI attribution in commits or PRs: no `Co-Authored-By` trailer, no "Generated with" line. Put `{"attribution": {"commit": "", "pr": ""}}` in `.claude/settings.json` and check it against the current Claude Code docs.
- Never print, copy or commit secrets. Keep `.env.example` current.
- Keep `README.md` current. A PR that changes features, setup, commands or progress updates it in the same PR.
- Use the latest stable version of every library. Read its current docs before using it, and commit lockfiles.
- Do not add features that are not in this spec.
- Refer to `docs/` files by plain path. Do not `@` import them, because imports load at startup.
- Each step in `docs/steps.md` names the docs it needs. Read only those.
- Start of each session: read `STATUS.md`. After each step, update `STATUS.md` in the same PR (parallel steps: see `docs/parallel.md`). Start a fresh session for the next step.
- The repo's first commit (empty) is made by the owner. Step 0 is done in its own worktree and PR. Its check: every requirement is in exactly one file.

## Deployment rules

Read `docs/deploy.md` before any deploy work.

- Netlify and Render auto-deploy from `main`.
- When the owner says a PR is merged, check the deploys, test the live site, and report what passed and failed, with evidence.
- Fix a broken deploy in a new worktree and PR. Never patch the live service.
- Reading status and logs is fine. Ask before you create, change or delete any resource, trigger a deploy, or change an environment variable.
- Do not read secret values through an MCP server. List the variable names you need, and the owner enters the values in the dashboards.
- The live database is read-only for you. Schema changes and test writes go to a Neon development branch first.

## Index of `docs/`

| File | Content |
|---|---|
| `docs/steps.md` | Step 0, steps 1 to 7 with checks, stretch step 8, Nix setup |
| `docs/parallel.md` | Roles, flow, worktrees and shared files when two builders work at once |
| `docs/behaviour.md` | What the agent does: answers, tools, refund rules, approval, limits |
| `docs/retrieval.md` | Documents, ingestion pipeline, Docling and memory limits |
| `docs/shop-facts.md` | Seed facts and seed orders |
| `docs/evals.md` | The 30 eval cases and what to report |
| `docs/v2/spec.md` | Version 2: scope, tenant isolation, widget, order API, dashboards, uploads and its own steps 0 to 7. Starts after the owner tags `v1.0` |
| `docs/v2/api.md` | Endpoints of version 2, who may call them, and which step builds them |
| `docs/v2/steps-3-4.md` | How to build steps 3 and 4 of version 2 in parallel: files, traps and tests of each builder |
| `docs/deploy.md` | MCP setup, first deploy, resetting the demo orders, checks after a merge, live tests, database changes. Definition of done: live URL, repo, results, what the owner can explain |
