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

## After a merge

1. Check that the Netlify and Render deploys finished and used the merged commit.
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

The refund approval changes order 1001, so the next run fails until the orders are seeded again. Tell the owner when a reset is needed.

## Database changes

- Take the development branch's connection string from `DATABASE_URL` in the local `backend/.env`. Load it with `--env-file`, without opening the file.
- Schema changes are Alembic migrations (commands in `backend/CLAUDE.md`). They never run automatically on a deploy.
- Before a live migration, show the owner the plan: the SQL, its effect on existing data, the result on the development branch, how to undo it, and the command to run. The owner runs it.

## Done

- Live URL, public repo, 30-case results in the README.
- Owner can explain: retrieval, the graph, why refund rules live in code, the interrupt and resume, and two eval failures.
