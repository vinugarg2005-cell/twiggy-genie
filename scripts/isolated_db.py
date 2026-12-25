"""Temporary schema in a separate PostgreSQL database for tests and real evaluations."""

from contextlib import contextmanager
from uuid import uuid4

from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import create_engine, make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from alembic import command
from app.core.config import Settings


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
        raise ValueError("TEST_DATABASE_URL must target a separate database ending in _test")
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
