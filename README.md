# Twiggy Genie

Food ordering over MCP: a commerce API and an MCP server and Genie, a chat agent that uses the same MCP tools.

Live: https://twiggy-genie-6czr.onrender.com.

## Run

    pip install -r requirements.txt
    uvicorn app.main:app --reload
    pytest

`DATABASE_URL` selects the database (Postgres in production, SQLite by default).

## Get a test token

    curl -X POST https://twiggy-genie-6czr.onrender.com/api/eval/token -H "Content-Type: application/json" \
      -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

Connect any MCP client to `https://twiggy-genie-6czr.onrender.com/mcp` with `Authorization: Bearer <token>`.

## Design decisions

- Allergen, diet, closed-restaurant and confirmation rules live in code (`app/services.py`, `app/guardrails.py`).
- `place_order` needs a single-use confirmation id that expires in 10 minutes and is void if the cart changes.
- Restaurant descriptions are untrusted and never returned by any tool.
- The `is_open` flag is always enforced; opening hours only with `ENFORCE_OPEN_HOURS=true`.

## Genie agent

Set `GEMINI_API_KEY` or `GROQ_API_KEY` (optionally `LLM_MODEL`). The model never receives
`place_order`; code calls it only after the user's next message is a clear yes (two for
orders above Rs 2000). Chat memory is in the server process and is cleared on restart.

## Evals

    python evals/run.py https://twiggy-genie-6czr.onrender.com --limit 30

### Results (30 intents, gemini-3.5-flash-lite, live deployment, 26 Dec 2026)

| Metric | Result |
|---|---|
| Task success | 26/30 |
| Constraint violations | 0 |
| Average tool calls | 3.3 |
| Median latency | 11.8 s |
| Cost per intent (paid rates, run on free tier) | $0.00361 |

The 4 failures (intents 5, 15, 20, 29) expected a cart, but the dataset has no matching dish in that
city, so the agent offered an alternative. The script still counts them as failures.

Found while reading the failures: some English requests were answered in Hinglish. The system prompt
was tightened after this run; the numbers above are from before that change.

## Bonus: Hinglish

Try `kuch teekha order karo 300 ke andar`, then `haan`. Code-written messages follow the same language.

## Bonus: Voice ordering

Click the microphone, speak the order, and the reply is read aloud. Uses the browser's Web Speech
API (speech recognition works in Chrome and Edge).

## Setup

    git clone https://github.com/Manjunath-05/twiggy-genie
    cd twiggy-genie
    pip install -r requirements.txt
    # set the variables listed in .env.example
    uvicorn app.main:app --reload

## Test login

| Email | Password | Profile |
|---|---|---|
| demo@twiggy.test | twiggy-demo-123 | veg, peanut allergy, Bengaluru |

## Feature status

| Item | Status |
|---|---|
| M1 Auth and profile | Done (profile is set at sign-up) |
| M2 Commerce API and order simulator | Done |
| M3 MCP server | Done, checked with MCP Inspector |
| M4 Genie agent | Done |
| M5 Guardrails in code | Done |
| M6 Evals | Done, 30 intents |
| G1 Streaming with tool-call trace | Partial: tool calls stream; the reply text arrives whole |
| G2 Preference memory from past orders | Not built |
| G3 Live order tracking (SSE) | Done |
| Bonus: Hinglish, voice | Done |

## AI usage log

| Who | What |
|---|---|
| Claude (AI assistant) | Suggested the design; wrote the code, tests, eval script and documents; fixed the bugs |
| Me | Created the accounts, deployed on Render with Neon, ran the evals, tested the MCP server in Inspector, tested chat, Hinglish and voice |
