# Status

## Current step

Step 0 (split the spec): done, PR open for review. Next: step 1 in a fresh session, after the owner merges.

## Decisions

- Step 0 changed no requirement. Sections moved as written.
- `SPEC.md` was never tracked, so deleting it is not in this PR's diff. It was deleted from the working copy.
- Nix section lives in `docs/steps.md` (step 1 needs it). Layout lives in `AGENTS.md`, backend and frontend contents in each folder's `CLAUDE.md`.
- "Done" section lives in `docs/deploy.md`. Stretch (step 8) lives in `docs/steps.md`.
- Commits carry no AI attribution trailer, as the rules require.

## Open questions

- The worktree rule says `../countersign-step-N`, but the repo is `signoff`. Kept as written. Rename to `../signoff-step-N`?
- The first commit already exists and is not empty (it adds `README.md`). Accepted as is.
