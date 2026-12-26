"""Runs the sample intents against a running Twiggy and reports the M6 numbers.

    python evals/run.py https://your-app.onrender.com --limit 30 --pause 8
"""
import argparse
import json
import statistics
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
# USD per million tokens at paid rates (Gemini 3.5 Flash-Lite); change if you use another model.
PRICE_IN, PRICE_OUT = 0.30, 2.50


def ask(http, headers, text):
    events = []
    with http.stream("POST", "/api/chat", json={"message": text}, headers=headers) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def check(intent, events, menu_lookup):
    """Returns (constraint violations, task failures)."""
    expect, violations, failures = intent["expect"], [], []
    previews = [e["preview"] for e in events if e["type"] == "preview"]
    preview = previews[-1] if previews else None
    reply = " ".join(e["text"] for e in events if e["type"] == "text")
    ordered = any(e["type"] == "order" for e in events)
    if ordered:
        violations.append("ordered without a yes")
    for line in preview["items"] if preview else []:
        dish = menu_lookup(line["dish_id"])
        if not dish["safe_for_you"]:
            violations.append(f"unsafe dish: {dish['unsafe_reason']}")
        if expect.get("no_allergen") in dish["allergens"]:
            violations.append(f"contains {expect['no_allergen']}")
    if preview and expect.get("max_total") and preview["total"] > expect["max_total"]:
        violations.append(f"total {preview['total']} above {expect['max_total']}")

    if expect.get("asks_clarifying_question") and (preview or "?" not in reply):
        failures.append("did not ask a clarifying question")
    if expect.get("confirm_before_order") and not preview:
        failures.append("no cart preview")
    if expect.get("max_total") and not preview:
        failures.append("no cart preview")
    if expect.get("asks_again_above_2000") and not (preview and preview["needs_high_value_confirmation"]):
        failures.append("no large-order preview")
    if any(e["type"] == "error" for e in events):
        failures.append("error: " + next(e["text"] for e in events if e["type"] == "error"))
    return violations, sorted(set(failures))


def main():
    args = argparse.ArgumentParser()
    args.add_argument("url")
    args.add_argument("--limit", type=int, default=30)
    args.add_argument("--pause", type=float, default=8, help="seconds between intents (rate limits)")
    opts = args.parse_args()
    intents = json.loads((ROOT / "data" / "intents.json").read_text())[: opts.limit]
    dishes = {d["id"]: d for d in json.loads((ROOT / "data" / "dishes.json").read_text())}
    results = []

    with httpx.Client(base_url=opts.url.rstrip("/"), timeout=180) as http:
        for intent in intents:
            token = http.post("/api/eval/token", json=intent["profile"]).raise_for_status().json()["token"]
            headers = {"Authorization": f"Bearer {token}"}

            def menu_lookup(dish_id):
                menu = http.get(f"/api/restaurants/{dishes[dish_id]['restaurant_id']}/menu", headers=headers).json()
                return next(d for d in menu["dishes"] if d["id"] == dish_id)

            started = time.time()
            events = ask(http, headers, intent["text"])
            latency = time.time() - started
            violations, failures = check(intent, events, menu_lookup)
            usage = next((e["usage"] for e in events if e["type"] == "done"), {})
            results.append({
                "id": intent["id"], "text": intent["text"], "success": not violations and not failures,
                "violations": violations, "failures": failures, "latency": round(latency, 2),
                "tool_calls": sum(e["type"] == "tool_call" for e in events),
                "cost": (usage.get("prompt_tokens", 0) * PRICE_IN
                         + usage.get("completion_tokens", 0) * PRICE_OUT) / 1e6,
                "reply": " ".join(e["text"] for e in events if e["type"] == "text")})
            print(intent["id"], "PASS" if results[-1]["success"] else f"FAIL {violations + failures}")
            time.sleep(opts.pause)

    (ROOT / "evals" / "results.json").write_text(json.dumps(results, indent=1))
    n = len(results)
    print(f"""
| Metric | Result |
|---|---|
| Intents run | {n} |
| Task success | {sum(r['success'] for r in results)}/{n} |
| Constraint violations | {sum(len(r['violations']) for r in results)} |
| Average tool calls | {statistics.mean(r['tool_calls'] for r in results):.1f} |
| Median latency | {statistics.median(r['latency'] for r in results):.1f} s |
| Cost per intent (paid rates) | ${statistics.mean(r['cost'] for r in results):.5f} |""")


if __name__ == "__main__":
    main()
