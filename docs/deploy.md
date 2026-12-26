# Deploy

Deploy targets are in the stack table in `AGENTS.md`. Step 7 is in `docs/steps.md`. The live checks below apply once step 7 has created the services.

## MCP servers

Use only these official servers. The owner runs the commands, signs in and approves access. Setup checked against the vendors' docs on 2026-12-25.

**Netlify** ([docs](https://docs.netlify.com/build/build-with-ai/agent-setup-guides/set-up-claude-code-for-netlify/)), in a terminal:

```
claude mcp add --transport http netlify https://mcp.netlify.com/mcp
```

**Render** ([docs](https://render.com/docs/mcp-server)), inside Claude Code. The plugin signs in through the browser, so no API key is stored:

```
/plugin install render@claude-plugins-official
/reload-plugins
```

**Neon** ([docs](https://neon.com/docs/ai/neon-mcp-server)), in a terminal. Replace `PROJECT_ID` and keep the quotes:

```
claude mcp add --transport http neon "https://mcp.neon.tech/mcp?projectId=PROJECT_ID&readonly=true&secrets=none"
```

Then run `/mcp` in Claude Code to sign in.

- The Neon URL sets the limits: one project, read-only, secrets hidden.
- The Netlify and Render docs describe no read-only mode. Their servers can change things, so only the rules in `AGENTS.md` and the permission prompts prevent it. Do not choose "always allow" for a tool that writes, and do not use bypass permissions mode for deploy work: it skips the prompts.
- The Netlify docs do not promise build logs through MCP. If they are missing, ask the owner for the log from the dashboard.

## First deploy

The owner does this once. `render.yaml` and `netlify.toml` hold the settings that are not secret.

**1. Live database.** In the Neon console, copy the connection string of the main branch. In the main checkout, create `backend/.env.live` with one line, `DATABASE_URL=...`. Git ignores this file.

Check the target first, in `backend/`, inside `nix develop`. This prints the host of the development database, then of the live one:

```sh
uv run --env-file .env python -c "from app.db import engine; print(engine().url.host)"
uv run --env-file .env --env-file .env.live python -c "from app.db import engine; print(engine().url.host)"
```

The two must differ, and the second must be the main branch's host in the Neon console. If not, stop: the next commands would write to the wrong database.

Then set up the live database. If the first command says that `orders` already exists, stop: there is an older table, so decide what to do with it first.

```sh
uv run --env-file .env --env-file .env.live alembic upgrade head &&
uv run --env-file .env --env-file .env.live python -m app.seed &&
uv run --env-file .env --env-file .env.live python -m app.checkpoints &&
uv run --env-file .env --env-file .env.live --group ingest python -m app.ingest
```

The second file replaces the `DATABASE_URL` of the first.

**2. Render.** New > Blueprint, connect this repo and choose `main`. Render reads `render.yaml` and asks for the values it does not contain:

| Variable | Value |
|---|---|
| `FRONTEND_ORIGIN` | `https://<site name>.netlify.app`, with the name you want in step 3. No `/` at the end |
| `DATABASE_URL` | The same string as in `.env.live` |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | As in `backend/.env` |
| `GROQ_API_KEY`, `OPENROUTER_API_KEY` | As in `backend/.env` |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Optional, see Tracing below |

Open `https://<service name>.onrender.com/health`. It must show `{"status":"ok"}`.

**3. Netlify.** Add a project from this repo, and choose the site name. Netlify reads `netlify.toml`. Before the first deploy, add `VITE_API_URL` with the Render URL, with no `/` at the end. It is public, so do not mark it as secret. Vite puts it into the page during the build, so a later change needs a new deploy.

**4. Compare.** `FRONTEND_ORIGIN` on Render must be exactly the address of the live page. If not, the browser blocks the chat: change `FRONTEND_ORIGIN` in the Render dashboard and let the service deploy again. For the same reason, the chat does not work on Netlify's deploy previews.

## Tracing

Optional. The app runs the same without it. The owner does this once:

1. Create a project on [Langfuse Cloud](https://us.cloud.langfuse.com) in the US region, next to the backend. For another region, change `LANGFUSE_BASE_URL` in `render.yaml` and `backend/.env`.
2. Create API keys in the project settings.
3. Add `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` on Render, under Environment. Render does not ask for new variables of an existing service. For local traces, add the four `LANGFUSE_` lines of `.env.example` to `backend/.env`.

After the next chat, a trace named `chat` appears within a few seconds, in the environment `production` or `development`. If not, look for "Failed to export" in the Render log: the keys or the region are wrong.

## Reset the demo orders

Run by hand after someone refunds order 1001, in `backend/`, inside `nix develop`. It deletes all orders and refund requests, then adds the demo orders again. Check the target first, with the two host commands above.

```sh
uv run --env-file .env --env-file .env.live python -m app.seed
```

The delivery dates count from the day of the seed. After 20 days, order 1001 is too old to refund, so reset the orders at least that often.

## After a merge

1. Check the deploy of each side that the merge changed: `backend/` on Render, `frontend/` on Netlify. It must have finished and used the merged commit. The other side keeps its older commit.
2. Read the logs of both deploys, and the Render service log, for errors.
3. Run the live tests.
4. Report each check with its evidence: deploy status and commit, status code, reply text or log line.

## Live tests

Use only the seed orders in `docs/shop-facts.md`. Send each request once per deploy, to save model quota. Render's free service sleeps, so allow about a minute for the first one.

| Check | Request | Pass |
|---|---|---|
| Health | `GET /health` | 200 and `{"status": "ok"}` |
| Cited answer | How long do I have to return an item? | 30 days, with the source shown |
| Order lookup | Status of 1004, with its email | Shipped, not delivered |
| Refund approval | Refund 1001, then approve it in the staff view | Pending first, then refunded |
| Refused refund | Refund 1002 | Refused: more than 30 days since delivery |

The refund approval changes order 1001, so the next run fails until the orders are seeded again. Tell the owner when a reset is needed (command above).

## Database changes

- Take the development branch's connection string from `DATABASE_URL` in the local `backend/.env`. Load it with `--env-file`, without opening the file.
- Schema changes are Alembic migrations (commands in `backend/CLAUDE.md`). They never run automatically on a deploy.
- Before a live migration, show the owner the plan: the SQL, its effect on existing data, the result on the development branch, how to undo it, and the command to run. The owner runs it.

## Done

- Live URL, public repo, 30-case results in the README.
- Owner can explain: retrieval, the graph, why refund rules live in code, the interrupt and resume, and two eval failures.
