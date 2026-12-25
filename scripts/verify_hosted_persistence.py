"""Verify real chat/SSE and a pending approval across a Render Free restart.

Running this command explicitly authorizes one simulated order and restarting
the specified service. Requires an authenticated Render CLI. Tokens stay in
memory; only verification measurements are printed. Writes are never retried.
"""

import argparse
import json
import subprocess
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx2


def render(*args):
    result = subprocess.run(
        ["render", *args, "--output", "json", "--confirm"],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return json.loads(result.stdout) if result.stdout.strip() else None


def stream(http, path, body):
    events, reply, event = [], None, None
    start = time.monotonic()
    with http.stream("POST", path, headers={"Accept": "text/event-stream"}, json=body) as response:
        response.raise_for_status()
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
                events.append({"event": event, "seconds": round(time.monotonic() - start, 3)})
            elif line.startswith("data: ") and event == "run.completed":
                reply = json.loads(line[6:])
    assert reply and not reply["error"], "SSE run failed; do not retry an uncertain write"
    return reply, events


def restart_and_wait(service_id, old):
    assert old, "Expected an existing running instance"
    start = time.monotonic()
    render("restart", service_id)
    # A healthy response can still come from the old instance during rollout.
    # Wait for its disappearance and a ready replacement before checking state.
    while time.monotonic() - start < 180:
        instances = render("services", "instances", service_id)
        new = {i["id"] for i in instances}
        if new and not old & new and all(i["ready"] for i in instances):
            return new, round(time.monotonic() - start, 3)
        time.sleep(3)
    raise RuntimeError("Replacement instance was not ready; approval was not submitted")


def verify(base, service_id):
    assert urlsplit(base).scheme == "https", "Public verification requires HTTPS"
    services = [entry["service"] for entry in render("services")]
    service = next(s for s in services if s["id"] == service_id)
    assert service["serviceDetails"]["url"] == base, "URL must match the service being restarted"
    assert service["serviceDetails"]["plan"] == "free", "This verifier targets Render Free"
    with httpx2.Client(base_url=base, timeout=120, follow_redirects=False) as http:
        http.get("/ready").raise_for_status()
        token = (
            http.post(
                "/api/eval/token",
                json={"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 1000},
            )
            .raise_for_status()
            .json()["access_token"]
        )
        http.headers["Authorization"] = "Bearer " + token
        cid = (
            http.post("/api/chat/conversations", json={})
            .raise_for_status()
            .json()["conversation_id"]
        )
        path = "/api/chat/conversations/" + cid

        def send(message):
            return (
                http.post(
                    path + "/messages",
                    json={"message": message, "client_message_id": str(uuid4())},
                )
                .raise_for_status()
                .json()
            )

        recommendation = send("Recommend Mysore Masala Dosa from Chaat Hub 1")
        assert recommendation["assistant_message"]["cards"] and not recommendation["error"]
        added, add_events = stream(
            http,
            path + "/messages",
            {"message": "Add the first option", "client_message_id": str(uuid4())},
        )
        assert {"tool.started", "tool.completed", "cart.updated", "run.completed"} <= {
            e["event"] for e in add_events
        }
        assert added["cart"]["items"]
        preview = send("Preview my order for checkout")
        pending = preview["pending_approval"]
        assert pending and pending["type"] == "PLACE_ORDER"
        history = http.get(path + "/messages").raise_for_status().json()
        cart = http.get("/api/cart").raise_for_status().json()
        old = {instance["id"] for instance in render("services", "instances", service_id)}
        new, rollout_seconds = restart_and_wait(service_id, old)
        http.get("/ready").raise_for_status()
        assert http.get(path + "/messages").raise_for_status().json() == history
        assert http.get(path).raise_for_status().json()["pending_approval"] == pending
        assert http.get("/api/cart").raise_for_status().json() == cart
        assert http.get("/api/orders").raise_for_status().json() == []
        approved, approval_events = stream(
            http,
            path + "/approvals/" + pending["approval_id"] + "/resume",
            {"decision": "approve", "client_request_id": str(uuid4())},
        )
        assert approved["status"] == "COMPLETED" and not approved["pending_approval"]
        orders = http.get("/api/orders").raise_for_status().json()
        assert len(orders) == 1 and orders[0]["status"] in {"PLACED", "ACCEPTED"}
        return {
            "base_url": base,
            "old_instances": sorted(old),
            "replacement_instances": sorted(new),
            "rollout_wait_seconds": rollout_seconds,
            "history_cart_pending_approval_preserved": True,
            "checkpoint_resumed_after_replacement": True,
            "orders_before_approval": 0,
            "orders_after_approval": len(orders),
            "add_sse_events": add_events,
            "approval_sse_events": approval_events,
            "metrics": [r["metrics"] for r in (recommendation, added, preview, approved)],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--render-service", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.base_url.rstrip("/"), args.render_service), indent=2))
