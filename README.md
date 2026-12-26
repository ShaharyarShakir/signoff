# signoff

A demo support agent for a **fictional** online shop, Kettle & Co. It answers policy questions from the shop's documents and shows its sources, looks up orders, and issues (fake) refunds only after a person approves them.

**Live demo:** https://signoff-demo.netlify.app

The backend sleeps when nobody uses it, so the first message can take about a minute. If order 1001 was already refunded, the demo orders need a reset.

## What it does

- **Cited answers.** Policy answers come only from the shop's documents, with the source shown. If the documents don't cover a question, the agent is told to say so.
- **Order lookup.** The order number and email must both match. A wrong number and a wrong email get the same reply, so nobody can find out which orders exist.
- **Refunds that wait for a person.** The agent can only ask for a refund. The chat pauses until someone approves or rejects it in the staff panel.
- **Rules in code, not in the prompt.** An order must be delivered, within 30 days, not a sale item and not already refunded. The rules are checked at the request and again at the approval.

This is a demo: there is no staff login. Each visitor plays both customer and staff, and can only decide on refunds from their own chat.

## How it works

```mermaid
flowchart LR
    page["Shop page<br/>chat and staff panel"] -->|"POST /chat"| retrieve
    subgraph agent["Agent graph (FastAPI and LangGraph)"]
        retrieve["Retrieve<br/>documents"] --> answer["Answer<br/>(chat model)"]
        answer -->|"tool call"| tools["Tools<br/>order lookup, refund request"]
        tools -->|"result"| answer
        tools -->|"new refund request"| approval["Approval<br/>pauses the chat"]
        approval -->|"decision"| answer
    end
    answer -->|"streamed reply"| page
    page -->|"approve or reject"| approval
    retrieve --> db[("Neon Postgres<br/>documents, orders, chat state")]
    tools --> db
    approval --> db
```

- **Search** merges vector and full-text results, so it finds both similar meanings and exact words.
- **Chat state** is saved in Postgres, so a chat that waits for approval survives a restart.
- **Chat models** are tried in order: Cloudflare Workers AI, Groq, OpenRouter. If one fails before it has written anything, the next one answers.

| Part | Built with |
|---|---|
| Backend | Python, FastAPI, LangGraph, SQLAlchemy, Alembic |
| Frontend | React, TypeScript, Vite, TanStack Router and Query, Tailwind |
| Database | Neon Postgres with `pgvector` |
| Documents | Docling (PDF and DOCX to Markdown), LlamaIndex, `bge-small-en-v1.5` embeddings on Cloudflare Workers AI |

## Run it locally

You need [Nix](https://nixos.org/download/) with flakes on x86_64 Linux, a [Neon](https://neon.com) database, and a Cloudflare account id with a Workers AI token. Cloudflare turns text into vectors for the search and is the first chat model. Groq and OpenRouter keys are optional fallbacks. On other systems, install Python 3.14, `uv`, Node LTS, `pnpm` and PostgreSQL yourself.

**1. Open the dev shell**, in the repo folder. Use it in every terminal below.

```sh
nix develop
```

**2. Set up the backend.** Copy the example settings, then fill in `DATABASE_URL`, `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in `backend/.env`.

```sh
cd backend
cp .env.example .env
uv sync
```

**3. Prepare the database**, once per database. The last command reads the shop documents. It downloads PyTorch and Docling, so the first run is slow.

```sh
uv run --env-file .env alembic upgrade head
uv run --env-file .env python -m app.seed
uv run --env-file .env python -m app.checkpoints
uv run --env-file .env --group ingest python -m app.ingest
```

**4. Start the API** on http://localhost:8000.

```sh
uv run --env-file .env uvicorn app.main:app --reload
```

**5. Start the page** on http://localhost:5173, in a second terminal.

```sh
cd frontend
pnpm install
pnpm dev
```

## Try it

| Ask | What should happen |
|---|---|
| How long do I have to return an item? | 30 days, with the source |
| Where is order 1004? My email is dee@example.com | Shipped, not delivered yet |
| Refund order 1001, ana@example.com, it is too small | Waits for approval in the staff panel |
| Refund order 1002, ben@example.com, I changed my mind | Refused: delivered more than 30 days ago |

Order 1001 can be refunded only once. To reset the demo orders, run `uv run --env-file .env python -m app.seed` again. This deletes all orders and refund requests first.

## Tests

```sh
cd backend && uv run --env-file .env pytest
cd frontend && pnpm test && pnpm build
```

The backend tests start their own temporary Postgres. Only the search tests use your database and Cloudflare, and they are skipped without `--env-file .env`.

## Deploy

`render.yaml` holds the backend's settings and `netlify.toml` the frontend's. Both deploy from `main`. The steps for the first deploy, and the command to reset the live demo orders, are in [docs/deploy.md](docs/deploy.md).

## Progress

| Step | State |
|---|---|
| Document search | Done |
| Chat with cited answers | Done |
| Order lookup and refunds with approval | Done |
| Shop page, chat and staff panel | Done |
| Deploy to Netlify and Render | Done |
| Evals (30 cases) and tracing with Langfuse | Next |

Eval scores will be added here when they exist.

## Known limits

- One refund per message.
- The API must run as a single server process, because the rate limit and the one-reply-at-a-time lock are kept in memory.
- Search needs Cloudflare. If it is down or its free daily quota is used up, the chat shows an error, even though the chat model has fallbacks.
- Reloading the page starts a new conversation.
