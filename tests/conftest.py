import secrets
from contextlib import contextmanager
from uuid import uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from alembic import command
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.main import create_app


class TestSettings(Settings):
    __test__ = False
    test_database_url: SecretStr


@contextmanager
def isolated_database():
    config = TestSettings()
    url = make_url(config.test_database_url.get_secret_value())
    if (
        not url.database
        or not url.database.endswith("_test")
        or url.database == make_url(config.database_url.get_secret_value()).database
    ):
        pytest.fail("TEST_DATABASE_URL must target a separate database ending in _test")
    schema = f"test_{uuid4().hex}"
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.execute(CreateSchema(schema))
    scoped_url = url.update_query_dict({"options": f"-csearch_path={schema}"})
    database = create_engine(scoped_url)
    try:
        migration = Config("alembic.ini")
        migration.attributes["database_url"] = scoped_url
        command.upgrade(migration, "head")
        yield database
    finally:
        database.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()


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
