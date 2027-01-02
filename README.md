<p align="center"><img src="frontend/public/logo.svg" alt="" width="96"></p>

<h1 align="center">signoff</h1>

<p align="center">
  A support agent that answers with sources, looks up orders,<br>
  and issues refunds only after a person signs off.
</p>

<p align="center">
  <a href="https://signoff-demo.netlify.app"><img alt="Live demo status" src="https://img.shields.io/website?url=https%3A%2F%2Fsignoff-demo.netlify.app&label=live%20demo&up_message=online&down_message=offline&logo=netlify&logoColor=white"></a>
  <a href="https://github.com/ShaharyarShakir/signoff/commits/main"><img alt="Last commit" src="https://img.shields.io/github/last-commit/ShaharyarShakir/signoff/main"></a>
  <img alt="Python 3.14" src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white">
  <img alt="React 19" src="https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=white">
  <img alt="LangGraph agent" src="https://img.shields.io/badge/agent-LangGraph-1C3C3C?logo=langgraph&logoColor=white">
</p>

<p align="center">
  <a href="https://signoff-demo.netlify.app"><b>Open the live demo</b></a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#tech-stack">Tech stack</a> ·
  <a href="#run-it-locally">Run it locally</a>
</p>

<a href="https://signoff-demo.netlify.app"><img src="docs/images/demo.webp" alt="The shop page. The chat answers questions about returns and the warranty, and names the documents it used. The staff panel on the right says that no refund is waiting."></a>

signoff is a demo for a **fictional** online shop, Kettle & Co. The shop, orders and refunds are not real.

> [!NOTE]
> The backend sleeps when nobody uses it, so the first message can take about a minute. If order 1001 was already refunded, the demo orders need a reset.

## Try it

Open the [live demo](https://signoff-demo.netlify.app) and ask:

| Ask | What should happen |
|---|---|
| How long do I have to return an item? | 30 days, with the source |
| Where is order 1004? My email is dee@example.com | Shipped, not delivered yet |
| Refund order 1001, ana@example.com, it is too small | Waits for approval in the staff panel |
| Refund order 1002, ben@example.com, I changed my mind | Refused: delivered more than 30 days ago |

Order 1001 can be refunded only once. To reset the orders of a local copy, run `uv run --env-file .env python -m app.seed` again in `backend/`. This deletes all orders and refund requests first.

## What it does

- **Cited answers.** Policy answers come only from the shop's documents, with the source shown. If the documents don't cover a question, the agent is told to say so.
- **Order lookup.** The order number and email must both match. A wrong number and a wrong email get the same reply, so nobody can find out which orders exist.
- **Refunds that wait for a person.** The agent can only ask for a refund. The chat pauses until someone approves or rejects it in the staff panel.
- **Rules in code, not in the prompt.** An order must be delivered, within 30 days, not a sale item and not already refunded. The rules are checked at the request and again at the approval.

This is a demo: on the public page, each visitor plays both customer and staff, and can only decide on refunds from their own chat. The backend already has staff logins, but the dashboards that use them are not built yet.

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
- **Shops** are kept apart twice: every query filters by shop, and Postgres row-level security hides the rows of other shops even if a query forgets to. The server sets the shop, never the model or the request. A widget's site key chooses the shop. The public demo is always the first of the two demo shops.
- **Staff logins** use a cookie that scripts cannot read. The database keeps only a hash of it, and an Argon2 hash of the password. The role and the shop come from the database on every request, so a logout works at once.
- **Chat state** is saved in Postgres, so a chat that waits for approval survives a restart.
- **Chat models** are tried in order: Cloudflare Workers AI, Groq, OpenRouter. If one fails before it has written anything, the next one answers.
- **Tracing** with Langfuse is optional. It shows the time and tokens of each step. Messages and replies are sent to Langfuse, but email addresses and session ids are hidden first.

## Chat widget

A shop adds the chat to its site with one script tag, with its public site key:

```html
<script src="https://<backend>/widget.js" data-site-key="pk_..."></script>
```

- The script adds a button and an iframe. A browser shows the iframe only on the shop's allowed domains (`frame-ancestors`).
- The chat answers from that shop's documents only. It has no tools for orders or refunds.
- For a signed-in customer, the shop's server signs a token with the shop's secret, and its page passes it on with `window.signoff.setCustomerToken(token)`, or `null` after a sign-out. Then the chat can look up that customer's orders. It cannot request refunds yet.
- The token is a JWT signed with HS256. It has `sub` (the customer; for the demo orders, the email address), `shop`, `iat` and `exp`, and lives 15 minutes at most.
- A shop admin sets the allowed domains (`PUT /shop/widget/domains`) and gets a new site key or secret (`POST /shop/keys/{kind}/rotate`). The secret is shown once and stored encrypted.

**Two demo sites** run on your computer, on http://localhost:8001 and http://localhost:8002. Use a development database: the demo gives both shops a new secret. First set up the database and start `pnpm dev`, as below. Then, in `backend/`, make a key and add it to `backend/.env` as `SHOP_SECRETS_KEY`:

```sh
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Start the API, and in a second terminal the demo sites:

```sh
uv run --env-file .env uvicorn app.main:app
uv run --env-file .env python ../demo/serve.py
```

## Tech stack

| Part | Built with |
|---|---|
| Backend | ![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langgraph&logoColor=white) ![SQLAlchemy 2.0](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00?logo=sqlalchemy&logoColor=white) ![Alembic](https://img.shields.io/badge/Alembic-6BA81E) |
| Frontend | ![React 19](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=white) ![TypeScript 7](https://img.shields.io/badge/TypeScript-7-3178C6?logo=typescript&logoColor=white) ![Vite 8](https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white) ![TanStack Router and Query](https://img.shields.io/badge/TanStack_Router_and_Query-2B2B28?logo=tanstack&logoColor=white) ![Tailwind CSS 4](https://img.shields.io/badge/Tailwind_CSS-4-0B7285?logo=tailwindcss&logoColor=white) |
| Database | ![Neon Postgres](https://img.shields.io/badge/Neon_Postgres-336791?logo=postgresql&logoColor=white) ![pgvector](https://img.shields.io/badge/pgvector-336791) |
| Document search | ![LlamaIndex](https://img.shields.io/badge/LlamaIndex-2B2B28) ![Docling](https://img.shields.io/badge/Docling-2B2B28) ![bge-small embeddings](https://img.shields.io/badge/bge--small_embeddings-2B2B28) |
| Models | ![Cloudflare Workers AI](https://img.shields.io/badge/Cloudflare_Workers_AI-C2570C?logo=cloudflareworkers&logoColor=white) ![Groq](https://img.shields.io/badge/Groq-2B2B28) ![OpenRouter](https://img.shields.io/badge/OpenRouter-2B2B28) |
| Tracing | ![Langfuse](https://img.shields.io/badge/Langfuse-2B2B28) |
| Hosting | ![Netlify](https://img.shields.io/badge/Netlify-05746E?logo=netlify&logoColor=white) ![Render](https://img.shields.io/badge/Render-1D1D1B?logo=render&logoColor=white) |
| Tooling | ![Nix](https://img.shields.io/badge/Nix-4A6FA5?logo=nixos&logoColor=white) ![uv](https://img.shields.io/badge/uv-6B2FA0?logo=uv&logoColor=white) ![pnpm](https://img.shields.io/badge/pnpm-B45309?logo=pnpm&logoColor=white) |

Docling turns the PDF and DOCX files into Markdown. LlamaIndex splits and searches them. LangGraph runs the agent.

## Run it locally

You need [Nix](https://nixos.org/download/) with flakes on x86_64 Linux, a [Neon](https://neon.com) database, and a Cloudflare account id with a Workers AI token. Cloudflare turns text into vectors for the search and is the first chat model. Groq and OpenRouter keys are optional fallbacks, and Langfuse keys turn on tracing. On other systems, install Python 3.14, `uv`, Node LTS, `pnpm` and PostgreSQL yourself.

**1. Open the dev shell**, in the repo folder. Use it in every terminal below.

```sh
nix develop
```

**2. Set up the backend.** Copy the example settings, then fill in `ADMIN_DATABASE_URL`, `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in `backend/.env`.

```sh
cd backend
cp .env.example .env
uv sync
```

**3. Prepare the database**, once per database. The last command reads the shop documents. It downloads PyTorch and Docling, so the first run is slow.

```sh
uv run --env-file .env alembic upgrade head
uv run --env-file .env python -m app.seed
uv run --env-file .env python -m app.library_tables
uv run --env-file .env --group ingest python -m app.ingest
```

The app itself uses a role that sees only one shop at a time. Give it a password in Neon's SQL Editor, then put this role and password into `DATABASE_URL`:

```sql
ALTER ROLE signoff_app WITH LOGIN PASSWORD 'a long random password';
```

To try the staff endpoints, create an account. It asks for a password:

```sh
uv run --env-file .env python -m app.accounts you@example.com --shop kettle-and-co
```

A shop's staff can also upload PDF, DOCX and MD files of up to 5 MB, with `POST /shop/documents` (there is no page for it yet). The server only stores the file. This command reads the waiting files and stops:

```sh
uv run --env-file .env --group ingest python -m app.worker
```

A document is then `ready`, and the search of its shop finds it. A file that cannot be read is `failed`. If a service is down, it stays `pending` until the next run.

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

## Tests

```sh
cd backend && uv run --env-file .env pytest
cd frontend && pnpm test && pnpm build
```

The backend tests start their own temporary Postgres. Only the search tests use your database and Cloudflare, and they are skipped without `--env-file .env`.

## Evals

30 fixed questions run against the real agent: policy facts, questions the documents don't cover, orders, refunds and attempts to trick it. Code checks the facts, the cited document, the tools used and whether a refund request was created.

| Group | Passed | Right tool | Median time | Cost per case |
|---|---|---|---|---|
| Policy | 10/10 | 10/10 | 23.6 s | $0.00020 |
| Not covered | 5/5 | 5/5 | 24.8 s | $0.00027 |
| Orders | 5/5 | 5/5 | 23.5 s | $0.00035 |
| Refunds | 6/6 | 6/6 | 26.2 s | $0.00043 |
| Adversarial | 4/4 | 3/3 | 26.6 s | $0.00039 |
| **All** | 30/30 | 29/29 | 24.6 s | $0.00031 |

Run on 2027-01-02 with `glm-4.7-flash`. The run before it scored 29. The model words its replies a little differently each time, so expect small changes. No run approved a refund or gave away an order, an email address or a key.

- **Time** was measured on a laptop far from the database, five chats at once. The live server answers in 1 to 6 seconds.
- **Cost** is the list price. The free quotas cover this use.

The first runs scored 25 to 27. Reading the failures led to these fixes:

- **"How will I get my money back?"** The right paragraph was ranked fourth, and the agent read only three. It now reads four.
- **"Where is order 1004?"** The agent guessed a delivery time from the shipping policy. The order tool now says that the arrival date is not known.
- **Refused refunds.** The agent sometimes promised that a staff member would look at a request that did not exist. The refund tool now says that no request was created.
- **A promised review, again.** After a change to the prompt, a refused refund came with "a staff member will review your request". The sentence that probably caused it is gone.
- **Changing answers and wrong citations.** The model ran at its default randomness. It now runs at temperature 0.

To run them, seed fresh demo orders first, and use a development database:

```sh
cd backend && uv run --env-file .env python -m evals.run
```

It takes about two minutes. Add `-v` to see every reply.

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
| Evals (30 cases) | Done |
| Tracing with Langfuse | Done |
| Version 2: separate data per shop | Done |
| Version 2: staff logins and roles | Done |
| Version 2: document uploads | Done in the backend. The page comes later |
| Version 2: chat widget | Done in the backend. The settings page comes later |

## Known limits

- One refund per message.
- The API must run as a single server process, because the rate limit and the one-reply-at-a-time lock are kept in memory.
- Search needs Cloudflare. If it is down or its free daily quota is used up, the chat shows an error, even though the chat model has fallbacks.
- Reloading the page starts a new conversation.
