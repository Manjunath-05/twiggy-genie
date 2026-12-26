# Twiggy Genie

Food ordering over MCP: a commerce API and an MCP server (Genie web agent in progress).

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
