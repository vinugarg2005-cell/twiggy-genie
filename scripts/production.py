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
    parser.add_argument("action", choices=["release", "serve"])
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
    if not settings.openai_api_key or not settings.openai_api_key.get_secret_value():
        raise ValueError("Configure OPENAI_API_KEY using deployment secrets")
    if args.action == "release":
        from app.agent.checkpoints import setup
        from app.db.session import get_engine
        from scripts.ingest_dataset import ingest

        command.upgrade(Config("alembic.ini"), "head")
        asyncio.run(setup(settings.database_url.get_secret_value()))
        with get_engine().begin() as db:
            ingest(db)
        print("Migrations, checkpoints and catalog initialized")
    else:
        uvicorn.run("app.main:app", host="0.0.0.0", port=port, access_log=False)


if __name__ == "__main__":
    main()
