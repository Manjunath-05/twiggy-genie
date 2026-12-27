# Architecture

    Claude Desktop / Cursor / Inspector ──MCP (Streamable HTTP, bearer)──┐
    Browser ── REST + SSE ── Genie agent ──MCP client (in process)───────┤
                                                                         v
                                             MCP tools ─> services + guardrails ─> Postgres

One FastAPI service, one Python process.

| File | Job |
|---|---|
| `app/main.py` | REST routes, MCP mount and token check, SSE |
| `app/mcp_server.py` | Eight typed MCP tools, thin wrappers over services |
| `app/services.py` | Search, ETA, cart, preview, place, track, cancel |
| `app/guardrails.py` | Allergen and diet rules |
| `app/agent.py` | Genie's tool loop and the yes-before-ordering rule |
| `app/auth.py` | scrypt password hashes, hashed bearer tokens |
| `app/db.py`, `app/seed.py` | Tables and dataset loading |

## Data model

users, tokens, restaurants, dishes, cart_items, confirmations, orders.
Every cart, confirmation and order carries a `user_id` and is checked against the caller.

## Why the confirmation id lives in code
A prompt is a request to a model, not a guarantee. `place_order` checks that the id belongs to the
caller, is unused, unexpired (10 minutes) and matches the current cart. It is claimed with a single
conditional UPDATE, so parallel calls cannot both succeed.

## Ask versus act
The model asks one question when a request is too vague to search; otherwise it builds a cart.
It is never given `place_order`. Code calls it only when the next user message is a clear yes.

## Prompt injection
Restaurant descriptions are never returned by any tool. No tool can change the delivery address.

## Trade-offs
- One service instead of three: simpler to deploy and explain, but the parts cannot scale separately.
- Code, not the model, decides when to order: safer, but only clear yes phrases are accepted.

## Other choices
- ETA = prep time + 5 minutes pickup + straight-line distance at 20 km/h.
- Order status is computed from the time since placement, so it survives restarts.

## Limitations
- An external MCP client's model could call preview and place without asking its user, or set
  `confirm_high_value` itself. The server cannot see the conversation. Genie enforces both in code.
- Chat memory is held in process memory.
- The default delivery point is the city centre; a typed address is not geocoded.
