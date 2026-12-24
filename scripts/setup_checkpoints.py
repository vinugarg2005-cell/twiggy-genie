"""Run the pinned LangGraph migrations once per database, after Alembic."""

import asyncio

from app.agent.checkpoints import setup
from app.core.config import get_settings

if __name__ == "__main__":
    asyncio.run(setup(get_settings().database_url.get_secret_value()))
    print("PostgreSQL checkpoints initialized")
