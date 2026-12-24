import secrets
import socket
import threading
import time
from types import SimpleNamespace

import httpx2
import pytest
import uvicorn
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from scripts.ingest_dataset import ingest


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
def live(race_engine):
    with race_engine.begin() as db:
        ingest(db)
    config = get_settings().model_copy(
        update={
            "jwt_secret": SecretStr(secrets.token_hex(32)),
            "eval_enabled": True,
            "eval_requests_per_minute": 300,
            "confirmation_ttl_seconds": 300,
            "simulation_seconds": (30, 90, 180, 300),
            "mcp_allowed_hosts": ["127.0.0.1:*"],
            "mcp_allowed_origins": ["http://127.0.0.1:*"],
        }
    )
    app = create_app(mcp_engine=race_engine, settings=config)

    def session():
        with Session(race_engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_session] = session
    app.dependency_overrides[get_settings] = lambda: config

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        config.mcp_server_url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False, ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started
            yield SimpleNamespace(
                url=f"http://127.0.0.1:{sock.getsockname()[1]}",
                engine=race_engine,
                config=config,
                app=app,
            )
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


@pytest.fixture
async def http(live):
    async with httpx2.AsyncClient(base_url=live.url, follow_redirects=False) as client:
        yield client


@pytest.fixture
def issue(http):
    async def issue_token(**changes):
        response = await http.post(
            "/api/eval/token", json={"city": "Bengaluru", "diet": "veg", "allergens": [], **changes}
        )
        response.raise_for_status()
        return response.json()["access_token"]

    return issue_token
