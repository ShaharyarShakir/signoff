# Parallel work

The short rules are in `AGENTS.md`. `docs/steps.md` marks which steps can run in parallel.

## Roles

| Role | Model | Does |
|---|---|---|
| Main session | Sonnet | Coordinates: asks the advisor, starts builders, passes on reviews, reports to the owner |
| `advisor` | Opus | Plans and reviews. Has no shell or edit tools, so it cannot change anything |
| `builder` | Sonnet | Builds one task in its own worktree |

The agents are defined in `.claude/agents/`.

## Flow

1. The advisor plans the split: tasks, files, checks and owners. The owner approves the plan.
2. The contract PR comes first. It holds the request and response models, the stream event format and the database schema, with no behaviour. Builders start after the owner merges it.
3. The main session starts the builders, each with a goal, the files it may edit, a check and a branch name (`step-N-short-name`).
4. When a builder reports, the main session writes the diff to a file outside the repo (`git diff origin/main...<branch>`). It gives the advisor that path, the worktree path and the test output.
5. The builder fixes what the advisor found. When the advisor says `Ready for PR`, the builder opens it.
6. The owner merges one PR. The builder of the other open branch merges `origin/main` into it (no rebase, so no force push), reruns its tests, pushes, and adds the new result to its PR.
7. When all the PRs are merged, the main session updates `STATUS.md` in a small PR of its own.

If a builder finds that the contract is wrong, both builders stop. The fix is a new contract PR.

## Worktrees

- Claude Code creates builder worktrees in `.claude/worktrees/`, from the latest `origin/main`. This replaces the Worktrunk rule in `AGENTS.md` for builders only, so the `.env` hooks do not run there. Never create a `.env` in a builder worktree.
- A new worktree has no installed packages and no `.env`. Install inside `nix develop`. For tests that need the database, use `--env-file` with the path of the owner's `backend/.env`.
- Builders share one development database and the same ports. Only one of them at a time may write to that database or run the servers.

## Shared files

Owned by one builder at a time: `backend/pyproject.toml`, `backend/uv.lock`, `frontend/package.json`, `frontend/pnpm-lock.yaml`, `flake.nix`, `flake.lock`, `backend/app/models.py`, `backend/migrations/`, `backend/app/schemas.py`, `frontend/src/types.ts`, `.config/wt.toml`, `.env.example` files, and `.claude/`. The other builder asks the main session for a change.

## PR description

- **What changed**
- **How it was tested:** commands and results
- **What to understand:** the idea or decision the owner should be able to explain
