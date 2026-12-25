"""Release setup and single-origin production entry point. No credentials in output."""

import argparse
import asyncio
import json
import os

import uvicorn
from alembic.config import Config

from alembic import command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["release", "serve", "start"])
    args = parser.parse_args()
    port = int(os.environ.get("PORT", "8000"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid PORT")
    host = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
    if host:
        os.environ["MCP_ALLOWED_HOSTS"] = json.dumps([host, "127.0.0.1:*"])
        os.environ["MCP_ALLOWED_ORIGINS"] = json.dumps(["https://" + host])
    os.environ["MCP_SERVER_URL"] = f"http://127.0.0.1:{port}/mcp"
    from app.core.config import get_settings

    settings = get_settings()
    from sqlalchemy import make_url

    database = make_url(settings.database_url.get_secret_value())
    if database.host and database.host.endswith(".neon.tech"):
        if "-pooler" in database.host:
            raise ValueError("Use a direct Neon connection for session advisory locks")
        if database.query.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
            raise ValueError("Neon requires TLS")
    if not settings.openai_api_key or not settings.openai_api_key.get_secret_value():
        raise ValueError("Configure OPENAI_API_KEY using deployment secrets")
    if args.action in {"release", "start"}:
        # Serialize startup across an old and new instance during a rollout.
        # This needs Neon's direct endpoint, not a transaction pooler.
        from sqlalchemy import text

        from app.agent.checkpoints import setup
        from app.db.session import get_engine
        from scripts.ingest_dataset import ingest

        engine = get_engine()
        with engine.connect() as lock:
            lock.execute(text("SELECT pg_advisory_lock(602702)"))
            try:
                command.upgrade(Config("alembic.ini"), "head")
                asyncio.run(setup(settings.database_url.get_secret_value()))
                with engine.begin() as db:
                    ingest(db)
            finally:
                lock.execute(text("SELECT pg_advisory_unlock(602702)"))
        print("Migrations, checkpoints and catalog initialized")
    if args.action in {"serve", "start"}:
        uvicorn.run("app.main:app", host="0.0.0.0", port=port, access_log=False)


if __name__ == "__main__":
    main()
