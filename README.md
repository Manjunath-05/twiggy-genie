# Twiggy Genie

Food ordering over MCP: a commerce API and an MCP server and Genie, a chat agent that uses the same MCP tools.

Live: https://twiggy-genie-6czr.onrender.com.

## Run

    pip install -r requirements.txt
    uvicorn app.main:app --reload
    pytest

`DATABASE_URL` selects the database (Postgres in production, SQLite by default).

## Get a test token

    curl -X POST https://YOUR-APP/api/eval/token -H "Content-Type: application/json" \
      -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

Connect any MCP client to `https://YOUR-APP/mcp` with `Authorization: Bearer <token>`.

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
