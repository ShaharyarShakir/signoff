# Frontend conventions

React, TypeScript, Vite, TanStack Router and Query, Tailwind, `pnpm`.

- Commit `pnpm-lock.yaml`.
- Screens (step 5): one shop page (decoration only) holding a chat with streaming and sources, and the approval panel, clearly labelled as the staff view.
- Read `docs/behaviour.md` before building the approval panel.

## Commands

Run in `frontend/`, inside `nix develop`.

- `pnpm install`: install dependencies.
- `pnpm dev`: page on http://localhost:5173.
- `pnpm test`: unit tests (Vitest).
- `pnpm build`: type check, then production build.
- Defaults work without a `.env`. To override them, copy `.env.example` to `.env`.
