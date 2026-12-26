"""Tests the agent's code rules with a scripted stand-in for the language model."""
import json

import pytest
from fastapi.testclient import TestClient

from app import config, llm


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app import db
    from sqlalchemy import create_engine
    engine = create_engine(f"sqlite:///{tmp_path_factory.mktemp('db')}/agent.db")
    db.Session.configure(bind=engine)
    from app import seed
    seed.engine = engine
    from app.main import app
    with TestClient(app) as c:
        yield c


def fake_model(dish_id, quantity, seen_tools):
    """Adds one dish, then talks. It never calls preview_order itself."""
    async def complete(messages, tools):
        seen_tools.update(t["function"]["name"] for t in tools)
        if messages[-1]["role"] == "tool":
            return {"content": "Added."}, {}
        args = json.dumps({"dish_id": dish_id, "quantity": quantity})
        return {"tool_calls": [{"id": "1", "type": "function",
                                "function": {"name": "add_to_cart", "arguments": args}}]}, {}
    return complete


def say(client, headers, text):
    r = client.post("/api/chat", json={"message": text}, headers=headers)
    return [json.loads(line[6:]) for line in r.text.split("\n\n") if line.startswith("data: ")]


def setup(client, monkeypatch, quantity):
    token = client.post("/api/eval/token", json={"city": "Bengaluru"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    found = client.get("/api/restaurants", headers=headers).json()
    dish = max(found["restaurants"][0]["matching_dishes"], key=lambda d: d["price"])
    seen = set()
    monkeypatch.setattr(llm, "complete", fake_model(dish["id"], quantity, seen))
    return headers, seen


def placed(events):
    return any(e["type"] == "order" for e in events)


def test_preview_is_forced_and_order_needs_yes(client, monkeypatch):
    headers, seen = setup(client, monkeypatch, 1)
    events = say(client, headers, "get me food")
    assert any(e["type"] == "preview" for e in events) and not placed(events)
    assert "place_order" not in seen          # the model never gets this tool
    assert placed(say(client, headers, "yes"))


def test_no_withdraws_the_preview(client, monkeypatch):
    headers, _ = setup(client, monkeypatch, 1)
    say(client, headers, "get me food")
    assert not placed(say(client, headers, "no"))


def test_large_order_needs_two_yes(client, monkeypatch):
    headers, _ = setup(client, monkeypatch, 20)
    say(client, headers, "food for the office")
    assert not placed(say(client, headers, "yes"))
    assert placed(say(client, headers, "yes"))


def test_allergy_said_in_chat_is_saved(client, monkeypatch):
    headers, _ = setup(client, monkeypatch, 1)
    say(client, headers, "dinner please, no peanuts")
    assert "peanut" in client.get("/api/profile", headers=headers).json()["allergens"]


def test_cart_summary_is_not_repeated(client, monkeypatch):
    headers, _ = setup(client, monkeypatch, 1)
    add_dish = llm.complete

    async def copies_summary(messages, tools):
        if messages[-1]["role"] == "tool":
            return {"content": "Shall I place it?\n\nCart from Somewhere:\n1 x Dish: Rs 1"}, {}
        return await add_dish(messages, tools)

    monkeypatch.setattr(llm, "complete", copies_summary)
    reply = [e["text"] for e in say(client, headers, "get me food") if e["type"] == "text"][0]
    assert reply.count("Cart from ") == 1


def test_hinglish_fixed_messages_and_allergy(client, monkeypatch):
    headers, _ = setup(client, monkeypatch, 1)
    first = say(client, headers, "khana order karo, mujhe peanut se allergy hai")
    assert "haan boliye" in [e["text"] for e in first if e["type"] == "text"][0]
    assert "peanut" in client.get("/api/profile", headers=headers).json()["allergens"]
