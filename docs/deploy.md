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

**1. Live database.** In the Neon console, copy the connection string of the main branch. In the main checkout, create `backend/.env.live` with one line, `ADMIN_DATABASE_URL=...`. Git ignores this file.

Check the target first, in `backend/`, inside `nix develop`. This prints the host of the development database, then of the live one:

```sh
uv run --env-file .env python -c "from app.db import admin_engine; print(admin_engine().url.host)"
uv run --env-file .env --env-file .env.live python -c "from app.db import admin_engine; print(admin_engine().url.host)"
```

The two must differ, and the second must be the main branch's host in the Neon console. If not, stop: the next commands would write to the wrong database.

Then set up the live database. If the first command says that `orders` already exists, stop: there is an older table, so decide what to do with it first.

```sh
uv run --env-file .env --env-file .env.live alembic upgrade head &&
uv run --env-file .env --env-file .env.live python -m app.seed &&
uv run --env-file .env --env-file .env.live python -m app.library_tables &&
uv run --env-file .env --env-file .env.live --group ingest python -m app.ingest
```

The second file replaces the `ADMIN_DATABASE_URL` of the first. Then give the app's role a password, in the Neon SQL Editor, on the main branch:

```sql
ALTER ROLE signoff_app WITH LOGIN PASSWORD 'a long random password';
```

**2. Render.** New > Blueprint, connect this repo and choose `main`. Render reads `render.yaml` and asks for the values it does not contain:

| Variable | Value |
|---|---|
| `FRONTEND_ORIGIN` | `https://<site name>.netlify.app`, with the name you want in step 3. No `/` at the end |
| `DATABASE_URL` | The string of `.env.live`, with the user `signoff_app` and its password. With the owner's role, the chat refuses to start |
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

## Move the live site to version 2, step 1

Once, by the owner, **before** merging the PR of this step. The new code needs the new tables. From the first command until the new deploy is live, chats answer but refund requests fail, so do it in one go.

1. **Rehearse.** In Neon, create a new branch from the live one. Do steps 3 to 5 with its connection string in `.env.live`, named `ADMIN_DATABASE_URL`. Then set `DATABASE_URL` to its `signoff_app` string, start the API on the laptop, and try one question and one approved refund. Run `alembic downgrade 0001` at the end. Go on only if all of this works.
2. In `backend/.env.live` and `backend/.env`, rename `DATABASE_URL` to `ADMIN_DATABASE_URL`. Put the live string back into `.env.live`. Create a second Neon branch of the live database, as a backup.
3. In a terminal inside `nix develop`, go to `backend/` of this step's worktree. Set `ENV` to the folder with the two files, and check that this prints the right host:

   ```sh
   ENV=/path/to/signoff/backend
   uv run --env-file $ENV/.env --env-file $ENV/.env.live python -c "from app.db import admin_engine; print(admin_engine().url.host)"
   ```

4. Move the data. The orders, documents and chats of version 1 go to the shop Kettle & Co:

   ```sh
   uv run --env-file $ENV/.env --env-file $ENV/.env.live alembic upgrade head &&
   uv run --env-file $ENV/.env --env-file $ENV/.env.live python -m app.library_tables
   ```

5. Give `signoff_app` a password, as in "First deploy".
6. On Render, change `DATABASE_URL` to that role. Save it without deploying.
7. Merge the PR, and check that the deploy starts. If not, start it by hand.
8. When the new code is live, reset the demo orders (next section). Not earlier: the old code would mix up the orders of the two shops.

To go back:

1. On Render, put the old `DATABASE_URL` back and deploy the commit before the merge.
2. Run `alembic downgrade 0001` with the same two files, from a checkout that has migration `0002`. This deletes the orders of the second shop.
3. Revert the merge in a new PR. Until then, a deploy from `main` breaks the site again.
4. The old code reads `DATABASE_URL`, so rename the variables in the two files back.

Chats from before the move start again from empty.

## Move the live site to version 2, step 2

Once, **before** merging the PR of this step. The migration only adds two tables and five functions, so the old code keeps working. In `backend/` of this step's worktree, inside `nix develop`:

1. Set `ENV` to the folder with `.env` and `.env.live`, and check that this prints the live host:

   ```sh
   ENV=/path/to/signoff/backend
   uv run --env-file $ENV/.env --env-file $ENV/.env.live python -c "from app.db import admin_engine; print(admin_engine().url.host)"
   ```

2. Add the tables:

   ```sh
   uv run --env-file $ENV/.env --env-file $ENV/.env.live alembic upgrade head
   ```

3. Merge the PR, and check that both deploys start. If the backend's does not, start it by hand.
4. Create the accounts, one command each. They ask for a password:

   ```sh
   uv run --env-file $ENV/.env --env-file $ENV/.env.live python -m app.accounts EMAIL --shop kettle-and-co
   uv run --env-file $ENV/.env --env-file $ENV/.env.live python -m app.accounts EMAIL --platform
   ```

5. Open `/health` on the Render address first, to wake the backend: Netlify waits only 26 seconds. Then check that `https://signoff-demo.netlify.app/api/health` answers `{"status":"ok"}`, and `/api/auth/me` answers 401.

To go back: deploy the commit before the merge, then run `alembic downgrade 0002` with the same two files. This deletes the accounts.

## Move the live site to version 2, steps 3 and 4

Once, before merging the PR of step 3 or step 4, whichever comes first. The migration only adds two tables, two functions and a trigger, so the old code keeps working. In `backend/`, inside `nix develop`, on a commit that has the migration:

```sh
ENV=/path/to/signoff/backend
uv run --env-file $ENV/.env --env-file $ENV/.env.live python -c "from app.db import admin_engine; print(admin_engine().url.host)" # must be the live host
uv run --env-file $ENV/.env --env-file $ENV/.env.live alembic upgrade head
```

To go back: first deploy the last commit before steps 3 and 4, then run `alembic downgrade 0003` with the same two files, on a commit that has `0004`. This deletes the uploaded documents, their chunks and the widget settings.

## Uploaded documents on the live site

The server only stores an upload. Read the waiting ones by hand, on the laptop, after the live database has migration `0004`. In `backend/`, inside `nix develop`, with `ENV` as above. Check the target first:

```sh
uv run --env-file $ENV/.env --env-file $ENV/.env.live python -c "from app.db import admin_engine; print(admin_engine().url.host)" # must be the live host
uv run --env-file $ENV/.env --env-file $ENV/.env.live --group ingest python -m app.worker
```

Before the first run, download Docling's models, in `backend/`. A slow download would count toward the 10 minutes that a file gets, and mark a good PDF as failed:

```sh
uv run --group ingest python -c "from app.ingest import docling_converter; from docling.datamodel.base_models import InputFormat; docling_converter().initialize_pipeline(InputFormat.PDF)"
```

The worker prints one line per document, with its id, and exits with 1 if a document has to wait. Run it again then. After an outage it can run at once. A document with another error is tried again 15 minutes later, and has failed after 3 attempts.

## Chat widget (version 2, step 4)

The owner does this once, after the migration above:

1. Make a key that encrypts the shops' secrets, inside `nix develop`, in `backend/`:

   ```sh
   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

2. On Render, under Environment, add it as `SHOP_SECRETS_KEY`. Keep a copy: with another key, every shop needs a new secret. Render sets `RENDER_EXTERNAL_URL` by itself. Sites must load `widget.js` from that address: the chat refuses other origins.
3. To check after the deploys, with Kettle's site key from `GET /shop/widget`:

| Check | Request | Pass |
|---|---|---|
| Script | `GET <backend>/widget.js` | 200, JavaScript |
| Page | `GET <backend>/widget?site_key=...` | 200, and `frame-ancestors` lists exactly the shop's domains |
| Netlify blocks the page | `GET https://signoff-demo.netlify.app/api/widget?site_key=...` and `/api/widget.js` | 404 |
| Script of the chat | `GET https://signoff-demo.netlify.app/widget-app.js` | 200, with `Access-Control-Allow-Origin: *` |
| Demo page | One question on the public demo | An answer, as before |

A shop without a secret has no signed-in customers. Its admin makes one with `POST /shop/keys/customer_token/rotate`, after a login, and puts it on the shop's server. It is shown only once.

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

- Take the development branch's connection string from `ADMIN_DATABASE_URL` in the local `backend/.env`. Load it with `--env-file`, without opening the file.
- Schema changes are Alembic migrations (commands in `backend/CLAUDE.md`). They never run automatically on a deploy.
- Before a live migration, show the owner the plan: the SQL, its effect on existing data, the result on the development branch, how to undo it, and the command to run. The owner runs it.

## Done

- Live URL, public repo, 30-case results in the README.
- Owner can explain: retrieval, the graph, why refund rules live in code, the interrupt and resume, and two eval failures.
