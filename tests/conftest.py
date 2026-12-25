import secrets

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from scripts.isolated_db import isolated_database


@pytest.fixture(scope="session")
def engine():
    with isolated_database() as database:
        yield database


@pytest.fixture(scope="module")
def race_engine():
    # Committed setup and concurrent writes must never leak into the rollback-based tests.
    with isolated_database() as database:
        yield database


@pytest.fixture
def connection(engine):
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def settings():
    return get_settings().model_copy(
        update={
            "jwt_secret": SecretStr(secrets.token_hex(32)),
            "eval_enabled": True,
            "eval_requests_per_minute": 120,
        }
    )


@pytest.fixture
def client(connection, settings):
    def isolated_session():
        with Session(
            connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as db:
            yield db

    app = create_app()
    app.dependency_overrides[get_session] = isolated_session
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client:
        yield client
