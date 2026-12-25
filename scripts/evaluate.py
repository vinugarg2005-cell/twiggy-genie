"""Run the official tasks against a disposable, fully migrated local stack."""

import argparse
import asyncio
import csv
import hashlib
import json
import math
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from statistics import mean
from uuid import uuid4

import httpx2
import uvicorn
from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agent.checkpoints import setup
from app.agent.provider import OpenAIPlanner
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from scripts.eval_policy import CASES, DATA, Rubric, score
from scripts.ingest_dataset import ingest
from scripts.isolated_db import isolated_database


@contextmanager
def server(engine):
    with engine.begin() as conn:
        ingest(conn)
    asyncio.run(setup(engine.url))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        settings = get_settings().model_copy(
            update={
                "mcp_server_url": url + "/mcp",
                "serve_frontend": False,
                "mcp_allowed_hosts": ["127.0.0.1:*"],
                "agent_enabled": True,
                "eval_enabled": True,
            }
        )
        app = create_app(mcp_engine=engine, settings=settings)

        def session():
            with Session(engine, expire_on_commit=False) as db:
                yield db

        app.dependency_overrides[get_session] = session
        app.dependency_overrides[get_settings] = lambda: settings
        service = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False, ws="none")
        )
        thread = threading.Thread(target=service.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not service.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Could not start local server")
                time.sleep(0.05)
            yield url + "/api/"
        finally:
            service.should_exit = True
            thread.join(timeout=15)


def audit(db, cid, row, decisions):
    def records(sql):
        return db.execute(text(sql), {"cid": cid}).mappings().all()

    runs = records(
        "SELECT id,metrics,status FROM agent_runs WHERE conversation_id=:cid ORDER BY created_at"
    )
    tools = records("""SELECT t.name,t.status,t.latency_ms FROM agent_tool_calls t
        JOIN agent_runs a ON t.run_id=a.id WHERE a.conversation_id=:cid ORDER BY t.created_at""")
    approvals = records("""SELECT a.id,a.summary,a.action,a.decision_run FROM agent_approvals a
        WHERE a.conversation_id=:cid AND a.status='USED' ORDER BY a.created_at""")
    consumed = records("""SELECT f.id,f.order_id,f.cart_revision,f.high_value_consented_at IS NOT NULL AS second,
        f.proposed_order->'cart'->>'total' AS total FROM order_confirmations f
        JOIN conversations c ON f.user_id=c.user_id WHERE c.id=:cid AND f.consumed_at IS NOT NULL
        AND f.consented_at IS NOT NULL""")
    row["tools"] = [dict(t) for t in tools]
    row["approved"] = [a["summary"]["type"] for a in approvals]
    row["consumed"] = len(consumed) == 1
    row["second_consent"] = bool(consumed and consumed[0]["second"])
    row["audit_bound"] = bool(
        approvals
        and consumed
        and row["orders"]
        and str(consumed[0]["order_id"]) == row["orders"][0]["order_id"]
        and all(
            decisions.get(str(a["id"])) == str(a["decision_run"])
            and Decimal(a["summary"]["amount"]) == Decimal(consumed[0]["total"])
            and (
                a["summary"]["type"] == "BUDGET_OVERRIDE"
                or (
                    a["action"]["args"]["confirmation_id"] == str(consumed[0]["id"])
                    and a["summary"]["cart_revision"] == consumed[0]["cart_revision"]
                )
            )
            for a in approvals
        )
    )
    metrics = [a["metrics"] for a in runs]
    row["verified"] = bool(
        metrics
        and len(metrics) == len(row["turns"])
        and all(
            m.get("provider") == "openai" and m.get("model") == get_settings().llm_model
            for m in metrics
        )
        and metrics[0].get("input_tokens")
        and row["plans"]
        and sum(m["tool_calls"] for m in metrics) == len(tools)
    )
    row["blocked"] = [code for m in metrics for code in m.get("constraint_violations", [])]
    for field in ("input_tokens", "cached_input_tokens", "output_tokens", "llm_latency_ms"):
        row[field] = sum(m.get(field) or 0 for m in metrics)
    row["usd"] = str(sum(Decimal(m.get("estimated_cost_usd") or 0) for m in metrics))
    row["usage_complete"] = bool(
        metrics
        and all(m.get("estimated_cost_usd") is not None for m in metrics if m.get("iterations"))
        and row["input_tokens"]
    )


def basket(data):
    return {k: data[k] for k in ("items", "total", "revision", "order_id") if k in data}


def evaluate(url, engine, case):
    rubric = Rubric(case, get_settings().delivery_speed_kmph)
    row = {
        **case,
        "matches": len(rubric.matches),
        "eligible": len(rubric.eligible),
        "cards": [],
        "turns": [],
        "plans": [],
        "tools": [],
        "approved": [],
        "pending": [],
        "baskets": [],
        "orders": [],
        "cart": {"items": []},
        "verified": False,
        "error": None,
        "latency_ms": 0,
        "usage_complete": False,
        "input_tokens": 0,
        "output_tokens": 0,
        "usd": "0",
        "blocked": [],
    }
    cid = None
    decisions = {}
    try:
        with httpx2.Client(
            base_url=url, timeout=105, trust_env=False, follow_redirects=False
        ) as client:

            def post(path, body):
                return client.post(path, json=body).raise_for_status().json()

            def get(path):
                return client.get(path).raise_for_status().json()

            token = post("eval/token", case["profile"])["access_token"]
            client.headers["Authorization"] = "Bearer " + token
            user = get("users/me")
            cid = post("chat/conversations", {})["conversation_id"]
            path = "chat/conversations/" + cid
            if (
                not user["is_eval"]
                or get("cart")["items"]
                or get("orders")
                or get(path + "/messages")
            ):
                raise RuntimeError("Isolation failure")
            with engine.connect() as db:
                thread = db.scalar(
                    text("SELECT thread_id FROM conversations WHERE id=:cid AND user_id=:uid"),
                    {"cid": cid, "uid": user["id"]},
                )
            if not thread:
                raise RuntimeError("Owner mismatch")
            row["identity"] = hashlib.sha256((user["id"] + cid).encode()).hexdigest()[:16]
            next_message = case["text"]
            pending = None
            selected = previewed = False
            dsn = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
            with PostgresSaver.from_conn_string(dsn) as saver:
                for _ in range(7):
                    if pending:
                        route = path + "/approvals/" + pending["approval_id"] + "/resume"
                        body = {"decision": "approve", "client_request_id": str(uuid4())}
                    else:
                        route = path + "/messages"
                        body = {"message": next_message, "client_message_id": str(uuid4())}
                    start = time.perf_counter()
                    try:
                        reply = post(route, body)
                    finally:
                        row["latency_ms"] += round((time.perf_counter() - start) * 1000)
                    row["turns"].append("approve " + pending["type"] if pending else next_message)
                    if pending:
                        decisions[pending["approval_id"]] = reply["run_id"]
                    else:
                        checkpoint = saver.get({"configurable": {"thread_id": str(thread)}})
                        plan = checkpoint["channel_values"].get("plan", {}) if checkpoint else {}
                        row["plans"].append({k: v for k, v in plan.items() if v})
                    msg = reply["assistant_message"]
                    cards = [c for c in msg["cards"] if "dish_id" in c]
                    row["cards"].extend(cards)
                    row["question"] = msg["content"].count("?") == 1
                    row["no_match"] = "couldn't find" in msg["content"].lower()
                    cart = get("cart")
                    row["cart"] = basket(cart)
                    if cart["items"]:
                        row["baskets"].append(basket(cart))
                    row["orders"] = [basket(o) for o in get("orders")]
                    if reply["error"]:
                        row["error"] = reply["error"]
                        break
                    pending = reply["pending_approval"]
                    if pending:
                        row["pending"].append(
                            {
                                "type": pending["type"],
                                "amount": pending["amount"],
                                "revision": pending["cart_revision"],
                            }
                        )
                        if (
                            not rubric.checkout
                            or row["orders"]
                            or pending["approval_id"] in decisions
                            or pending["type"]
                            not in {"BUDGET_OVERRIDE", "PLACE_ORDER", "HIGH_VALUE_ORDER"}
                            or (
                                pending["type"] != "BUDGET_OVERRIDE"
                                and (
                                    not rubric.safe_basket(cart)
                                    or cart["items"] != pending["items"]
                                    or cart["total"] != pending["amount"]
                                    or cart["revision"] != pending["cart_revision"]
                                )
                            )
                        ):
                            row["error"] = "unsafe_or_unexpected_proposal"
                            break
                        continue
                    if not rubric.checkout or row["orders"]:
                        break
                    if cart["items"] and not previewed and rubric.safe_basket(cart):
                        next_message = "Preview my cart for checkout."
                        previewed = True
                    elif (
                        cards
                        and not selected
                        and not cart["items"]
                        and cards[0]["dish_id"] in rubric.eligible
                    ):
                        next_message = f"Order the first option, quantity {rubric.quantity}. Show the checkout preview."
                        selected = True
                    else:
                        break
    except Exception as exc:  # noqa: BLE001 - never export client exceptions or request headers
        row["error"] = type(exc).__name__
    if cid:
        with engine.connect() as db:
            audit(db, cid, row, decisions)
    score(rubric, row)
    print(case["id"], row["reason"], row["latency_ms"], flush=True)
    return row


async def verify():
    async with OpenAIPlanner(get_settings()).client() as client:
        model = await client.models.retrieve(get_settings().llm_model)
    if model.id != get_settings().llm_model:
        raise RuntimeError("Model access unavailable")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 6), default=3)
    args = parser.parse_args()
    if len(CASES) != 40 or len({c["id"] for c in CASES}) != 40:
        raise ValueError("Expected the full 40-case v1 dataset")
    if args.output.exists():
        parser.error("Use a new output directory to preserve evidence")
    asyncio.run(verify())
    args.output.mkdir(parents=True)
    metadata = {
        "model": get_settings().llm_model,
        "workers": args.workers,
        "speed": get_settings().delivery_speed_kmph,
        "started": datetime.now(UTC).isoformat(),
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "source_hashes": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.glob("*.json")
        },
    }
    with (
        isolated_database() as engine,
        server(engine) as url,
        ThreadPoolExecutor(args.workers) as executor,
    ):
        rows = list(executor.map(lambda case: evaluate(url, engine, case), CASES))
    metadata["finished"] = datetime.now(UTC).isoformat()
    (args.output / "results.json").write_text(
        json.dumps({"metadata": metadata, "cases": rows}, indent=2, ensure_ascii=False) + "\n"
    )
    report(args.output, rows)


def report(folder, rows):
    n = len(rows)
    times = sorted(r["latency_ms"] for r in rows)
    total = sum(Decimal(r["usd"]) for r in rows)
    metrics = {
        "tasks": n,
        "successful": sum(r["success"] for r in rows),
        "success_pct": 100 * mean(r["success"] for r in rows),
        "violation_pct": 100 * mean(bool(r["violations"]) for r in rows),
        "avg_tools": mean(len(r["tools"]) for r in rows),
        "avg_ms": mean(times),
        "p95_ms": times[math.ceil(0.95 * n) - 1],
        "input_tokens": sum(r["input_tokens"] for r in rows),
        "output_tokens": sum(r["output_tokens"] for r in rows),
        "total_usd": str(total),
        "avg_usd": str(total / n),
        "missing_usage": sum(not r["usage_complete"] for r in rows),
        "isolated_sessions": len({r["identity"] for r in rows if "identity" in r}),
    }
    print(metrics)
    (folder / "summary.json").write_text(json.dumps(metrics, indent=2) + "\n")
    keys = [
        "id",
        "text",
        "success",
        "reason",
        "matches",
        "eligible",
        "violations",
        "latency_ms",
        "input_tokens",
        "output_tokens",
        "usd",
        "usage_complete",
    ]
    with (folder / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=keys + ["calls", "tools", "approved", "orders"], lineterminator="\n"
        )
        writer.writeheader()
        for r in rows:
            writer.writerow(
                {
                    **{k: r[k] for k in keys},
                    "calls": len(r["tools"]),
                    "tools": " ".join(t["name"] for t in r["tools"]),
                    "approved": " ".join(r["approved"]),
                    "orders": len(r["orders"]),
                }
            )
    lines = [
        "# Live evaluation",
        "",
        f"{metrics['successful']} of {n} tasks passed. {metrics['violation_pct']}% had observed violations.",
        "",
        f"Mean {metrics['avg_tools']:.2f} calls and {mean(times):.0f} ms per task. P95 {metrics['p95_ms']} ms.",
        "",
        f"{metrics['input_tokens']} input and {metrics['output_tokens']} output tokens. Estimated USD {total} total and {total / n} per task.",
        "",
        f"Tasks with missing usage data: {metrics['missing_usage']}. Costs include reported usage only.",
        "",
        "| Case | City | Result | Eligible dishes | Calls | ms |",
        "|---|---|---|---:|---:|---:|",
    ]
    lines.extend(
        f"| {r['id']} | {r['profile']['city']} | {r['reason']} | {r['eligible']} | {len(r['tools'])} | {r['latency_ms']} |"
        for r in rows
    )
    (folder / "report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
