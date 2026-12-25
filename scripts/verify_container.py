"""Verify the built production image on loopback with a disposable database schema."""

import asyncio
import os
import socket
import subprocess
import time
from uuid import uuid4

import httpx2

from app.core.config import get_settings
from scripts.isolated_db import isolated_database
from scripts.verify_deployment import verify


def ready(base):
    for _ in range(100):
        try:
            if httpx2.get(base + "/ready", timeout=2).status_code == 200:
                return
        except httpx2.RequestError:
            pass
        time.sleep(0.2)
    raise RuntimeError("Container readiness failed")


def main():
    settings = get_settings()
    with isolated_database() as engine:
        env = dict(os.environ)
        values = {
            "DATABASE_URL": engine.url.set(host="host.docker.internal").render_as_string(
                hide_password=False
            ),
            "JWT_SECRET": settings.jwt_secret.get_secret_value(),
            "OPENAI_API_KEY": settings.openai_api_key.get_secret_value(),
            "EVAL_ENABLED": "true",
            "LLM_LIMITS_ENABLED": "true",
        }
        env.update(values)
        flags = [part for key in values for part in ("-e", key)]
        image = "twiggy-genie:phase6b"
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                *flags,
                image,
                "python",
                "-m",
                "scripts.production",
                "release",
            ],
            env=env,
            check=True,
        )
        name = "twiggy-verify-" + uuid4().hex[:12]
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        subprocess.run(
            ["docker", "run", "-d", "--name", name, "-p", f"127.0.0.1:{port}:8000", *flags, image],
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        try:
            binding = subprocess.check_output(["docker", "port", name, "8000"], text=True).strip()
            base = "http://" + binding
            ready(base)
            asyncio.run(verify(base))
            with httpx2.Client(base_url=base, timeout=100) as http:
                token = (
                    http.post(
                        "/api/eval/token",
                        json={"city": "Bengaluru", "diet": "veg", "allergens": []},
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
                path = "/api/chat/conversations/" + cid + "/messages"
                reply = (
                    http.post(
                        path,
                        json={
                            "message": "Recommend Mysore Masala Dosa from Chaat Hub 1",
                            "client_message_id": str(uuid4()),
                        },
                    )
                    .raise_for_status()
                    .json()
                )
                assert reply["assistant_message"]["cards"]
                subprocess.run(["docker", "restart", name], check=True, stdout=subprocess.DEVNULL)
                ready(base)
                assert len(http.get(path).raise_for_status().json()) == 2
                reply = (
                    http.post(
                        path,
                        json={"message": "Add the first option", "client_message_id": str(uuid4())},
                    )
                    .raise_for_status()
                    .json()
                )
                assert reply["cart"]["items"] and not reply["error"]
                print(
                    "Conversation history and checkpoint choices recovered after container restart"
                )
            subprocess.run(
                ["npm", "test", "--prefix", "frontend"],
                check=True,
                env={**os.environ, "PLAYWRIGHT_BASE_URL": base},
            )
        finally:
            subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["docker", "rm", name], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
