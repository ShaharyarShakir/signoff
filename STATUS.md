# Status

## Current step

Steps 0, 1, 2, deployment rules, parallel setup and the API and database contract (#6): merged.

- Step 3, chat with cited answers: merged (#10).
- Step 5, frontend: merged (#8, redesign in #9). Its check, the full refund flow in the browser, passed with step 4's code.
- Step 4, order lookup and refunds with approval: merged (#11).

- Step 7, first part, embeddings on Cloudflare: merged (#14).
- Step 7, second part, settings for Render and Netlify: merged (#15).
- Step 7, first deploy: live at https://signoff-demo.netlify.app, with the API at https://signoff-api-ggnt.onrender.com. All live tests passed, and so did the refund flow in the browser.

- Step 6, evals: merged (#21). Fixes for the failures: merged (#22). 29 of 30 in the last run.
- Step 6, Langfuse tracing: merged (#23). The keys are on Render since 2026-12-26. Traces arrive: the five requests of the live tests show up in Langfuse.

## Reminders for the owner

Remind the owner at the start of each session.

- [ ] Merge the contract PR of steps 3 and 4. The builders start after that.
- [ ] Before merging step 3 or step 4: add migration `0004` to the live database (`docs/deploy.md`, "Move the live site to version 2, steps 3 and 4").
- [ ] Before step 6: create the staff accounts (`docs/deploy.md`). The email addresses can be made up.

The owner has exams until about 2027-01-04. Ask only what cannot be decided without them.

`v1.0` is tagged on commit `8b1f5d3`.

## Version 2

The spec is in `docs/v2/spec.md`. Its step 0 is the audit of v1 below. The owner allowed step 1 before the tag `v1.0`, which goes on commit `8b1f5d3`.

- Step 1, separate data per shop: merged (#25) and live since 2026-12-26.

The move of the live database, on 2026-12-26:

- #25 was merged before the move. Saving the Langfuse keys on Render then deployed `main`, and `POST /chat` answered 500 until the move was done. `GET /health` stayed at 200, because it does not use the database.
- The owner chose to skip the rehearsal and let the agent change the live database, this one time. A `pg_dump` backup was made first. It is on the owner's laptop, not in the repo.
- After the move, all five live tests passed on commit `0e003fa`, including the approved refund. With the app's role, each shop sees only its own rows.
- Replies took 11 to 15 seconds, with four chats at once.

Decisions of step 1:

- The app has its own database role, `signoff_app`, because Neon's owner role bypasses row-level security. The chat refuses to start with any other role that does.
- Each transaction sets its shop. A setting per connection would leak to other clients through Neon's pooler.
- The shop is part of the LangGraph `thread_id`, and in the metadata of each document chunk. The libraries own those tables, so we cannot add columns to them.
- Until step 2 brings logins, `current_shop()` always returns the first demo shop.

- Step 2, staff logins and roles: merged (#27) and live since 2026-12-27. Migration `0003` is on the live database: a false login cookie gets 401 there, not 500. A real login was tested on the development database only, for both roles.
- Steps 3 and 4: the contract is in review. It adds the tables and shapes, without behaviour.

Decisions of step 2:

- `pwdlib` hashes the passwords, and the sessions are our own table. The owner chose this. `fastapi-users` is in maintenance mode and needs async database code. Neon Auth does not support a frontend and backend on different domains yet.
- No sign-up and no password reset on the site. The owner creates accounts with a command.
- A login happens before the shop is known, so row-level security cannot protect the accounts. The app has no rights on the two tables, only on five narrow database functions.
- A password check uses 19 MB instead of the default 64 MB, one at a time, because of the memory limit on Render.
- The login limit counts all logins together: 10 per minute. Somebody could use it up and block the staff for a while. A limit per address would not help, because a caller can fake its address. Look at this again in step 5, when only signed-in staff can approve refunds.
- Staff pages use `/api` on the Netlify address, so browsers do not treat the login cookie as one from another site.
- The public staff panel stays until step 5. The owner chose this.

Decisions of the contract for steps 3 and 4, made by the agents while the owner has exams:

- Deleting a document deletes its chunks with a database trigger. So the app still may only read chunks. A chunk names its document as `upload_id`, because LlamaIndex overwrites `document_id`.
- The app can store a file, but cannot read it back or change its status. Only the worker can.
- The worker is a command that empties the queue and stops. One that keeps asking would keep the Neon database awake.
- The site keys of the demo shops are fixed in the migration. They are public by design.
- Allowed domains are exact addresses, without wildcards.
- A shop's secret for customer tokens is encrypted with Fernet. Its key will be `SHOP_SECRETS_KEY` on Render, needed when step 4 goes live.
- Without a site key, `POST /chat` stays the public demo of version 1 until step 5.
- The widget cannot ask for refunds until step 5. Until then visitors approve refunds themselves, which is fine only on the demo page.

Audit of v1 on 2026-12-26:

| v1 part | State |
|---|---|
| Steps 1 to 5 | Done. 113 backend and 13 frontend tests pass |
| Step 6, evals | Done (#21) |
| Step 6, Langfuse tracing | Done (#23). Live traces confirmed |
| Step 7, frontend | Live, on the newest commit |
| Step 7, backend | Live on #27, which includes version 2, step 2. Merges start a deploy again since 2026-12-27 |
| Branch protection for `main` | On since 2026-12-26: ruleset `protect main`, with no bypass. It requires a PR, and blocks force pushes and deletion |
| Step 8, MCP server | Not built. It was a stretch goal, so it does not block `v1.0` |
| The old name `countersign` | In no file. Only two folders of merged worktrees still have it |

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

- Step 3: three free chat providers, tried in order: Cloudflare, Groq, OpenRouter. The first OpenRouter model (Gemma) was always rate limited, so it is now Nemotron Super.
- Step 4: the model only asks for a refund. Code checks the rules, at the request and again at the approval.
- Step 4: the chat state is saved once per turn, because saving every step made each message several seconds slower.
- Step 4: the Neon development branch has the new tables, the chat state tables and fresh demo orders.
- Step 5: the owner chose a shop page with a chat widget and a dark staff panel, in black and warm grey, with real product photos.
- Chat look: the prompt asks for short, plain sentences, and the page draws leftover Markdown and turns `[1]` into a small button. The sources are one line that opens, at the owner's request.
- Step 7: embeddings moved to Cloudflare. Peak memory fell from 458 to 231 MB (laptop: the server with 20 searches, and again with three real chats). With `cls` pooling its vectors equal the old local ones (cosine 1.0000). Its default, `mean`, does not match.
- Step 7: Render runs in Ohio, next to the Neon database. In a rehearsal of its build and start commands on the laptop, the server used about 280 MB at its peak.
- Step 7: Netlify builds with Node 24, not 26 as in the dev shell. Netlify installs pnpm with Corepack, which newer Node versions no longer include.
- Step 7: the owner resets the demo orders by hand for now. A copy of the orders for each visitor may come after the deploy.
- Step 7: live replies take 1 to 6 seconds, and the server used about 292 MB of 512 after the tests. The slow ones seen before came from the distance between the laptop and the database.
- Step 7: for order 1004, the agent also guessed a delivery window from the shipping policy, without a source. Look at this in the evals.
- Step 6: the evals call the same code as `POST /chat`, inside one process, so the rate limit does not stop them.
- Step 6: after the first runs, four checks were corrected, because they judged a reply differently than a person would. Two made it stricter (a refusal may not promise a staff review), two more lenient (a refusal may cite the returns policy, and "I don't see an order" counts as not found).
- Step 6: temperature 0 did more than any prompt change. With the same prompt, runs went from 25, 26 and 29 to 29 and 30.
- Step 6: Langfuse gets the messages and replies, but not email addresses, session ids or error messages. A hash of the session id groups the traces of one chat. A refund and the reply to its decision are two traces.
- Step 6: the first traces (30 evals, five at once, on the laptop) show that nearly all the time goes to the chat model: a median of 15 seconds per call, against 2 for the search and 1 for the tools.
- After the deploy of #22, live replies took 7 to 24 seconds, up from 1 to 6. The likely cause is the chat model. Check it in the live traces.
- Live tests of #23 on 2026-12-26: health, cited answer, order 1004 and the refusal for order 1002 passed. Replies took 15 to 18 seconds, with four sent at once just after a cold start.
- README: written before step 7, at the owner's request, and kept current in every PR from now on. Step 7 adds the live link, step 6 the eval scores. After the deploy it got badges, a screenshot and a tech stack table. The logo is `frontend/public/logo.svg`, a chat bubble with a check mark. The browser tab uses the same file.

## Open questions

- The Render and Netlify MCP servers are signed in. The owner still has to decide on the Neon one.
- Neon's docs advise against connecting its MCP server to a production database, even read-only. Accept this for demo data, or leave the Neon server out?

- `nixos-unstable` has pnpm 12.9.0, but the latest release is 12.30.1. `uv` is current (0.14.0). Add an overlay for pnpm, or wait for nixpkgs?

- The first commit already exists and is not empty (it adds `README.md`). Accepted as is.
