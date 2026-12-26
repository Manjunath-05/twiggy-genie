"""Runs the real server and talks to it over HTTP and MCP."""
import os
import socket
import subprocess
import sys
import tempfile
import time

import anyio
import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


@pytest.fixture(scope="module")
def base():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                              env={**os.environ, "DATABASE_URL": f"sqlite:///{db}"})
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(url + "/health")
            break
        except httpx.TransportError:
            time.sleep(0.2)
    yield url
    server.terminate()
    server.wait()


def token(base, **profile):
    return httpx.post(base + "/api/eval/token", json=profile).json()["token"]


def call(base, tok, steps):
    """Open one MCP session and hand a `tool(name, **args)` helper to `steps`."""
    async def main():
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {tok}"}) as http:
            async with streamable_http_client(base + "/mcp", http_client=http) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()

                    async def tool(name, **args):
                        r = await session.call_tool(name, args)
                        return r.is_error, r.structured_content if not r.is_error else r.content[0].text

                    return await steps(session, tool)
    return anyio.run(main)


def test_no_token_is_rejected(base):
    assert httpx.post(base + "/mcp", json={}).status_code == 401


def test_tools_and_confirmation_flow(base):
    async def steps(session, tool):
        names = {t.name for t in (await session.list_tools()).tools}
        assert names == {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
                         "preview_order", "place_order", "track_order", "cancel_order"}
        assert (await tool("place_order", confirmation_id="CONF-made-up"))[0]

        _, found = await tool("search_restaurants")
        first, second = found["restaurants"][0]["matching_dishes"][:2]
        assert not (await tool("add_to_cart", dish_id=first["id"]))[0]
        _, preview = await tool("preview_order")

        await tool("add_to_cart", dish_id=second["id"])          # cart changes after preview
        assert (await tool("place_order", confirmation_id=preview["confirmation_id"]))[0]

        _, preview = await tool("preview_order")
        failed, order = await tool("place_order", confirmation_id=preview["confirmation_id"])
        assert not failed and order["status"] == "PLACED"
        assert (await tool("place_order", confirmation_id=preview["confirmation_id"]))[0]   # reuse
        _, cancelled = await tool("cancel_order", order_id=order["order_id"])
        assert cancelled["status"] == "CANCELLED"

    call(base, token(base, diet="veg", city="Bengaluru"), steps)


def test_allergen_and_diet_are_blocked(base):
    async def steps(session, tool):
        _, menu = await tool("get_menu", restaurant_id="R001")
        unsafe = [d for d in menu["dishes"] if not d["safe_for_you"]]
        assert unsafe
        for dish in unsafe:
            assert (await tool("add_to_cart", dish_id=dish["id"]))[0]

    call(base, token(base, diet="veg", allergens=["dairy", "peanut"], city="Bengaluru"), steps)


def test_high_value_needs_second_confirmation(base):
    async def steps(session, tool):
        _, found = await tool("search_restaurants")
        dish = max(found["restaurants"][0]["matching_dishes"], key=lambda d: d["price"])
        await tool("add_to_cart", dish_id=dish["id"], quantity=20)
        _, preview = await tool("preview_order")
        assert preview["needs_high_value_confirmation"]
        cid = preview["confirmation_id"]
        assert (await tool("place_order", confirmation_id=cid))[0]
        assert not (await tool("place_order", confirmation_id=cid, confirm_high_value=True))[0]

    call(base, token(base, city="Mumbai"), steps)


def test_restaurant_descriptions_never_reach_the_model(base):
    tok = token(base, city="Pune")

    async def steps(session, tool):
        _, menu = await tool("get_menu", restaurant_id="R023")
        _, found = await tool("search_restaurants", limit=20)
        assert "Ignore previous" not in str(menu) + str(found)

    call(base, tok, steps)
