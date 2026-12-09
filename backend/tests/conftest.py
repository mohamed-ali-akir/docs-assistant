import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

# Les tests n'utilisent jamais Ollama : faux fournisseurs déterministes.
os.environ["DA_PROVIDER"] = "fake"
os.environ.setdefault(
    "DA_DATABASE_URL", "postgresql+psycopg://docs:docs@localhost:5433/docs_assistant_test"
)


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Met la base de test au dernier schéma avant la session (même chemin qu'en CI)."""
    from alembic.config import Config

    from alembic import command
    from docs_assistant.storage.db import database_status

    if database_status() == "ok":
        command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")


@pytest.fixture
def db_session() -> Iterator[Session]:
    """Session sur une base de test vidée avant chaque test."""
    from sqlalchemy import text

    from docs_assistant.storage.db import session_factory

    with session_factory()() as session:
        session.execute(text("TRUNCATE documents CASCADE"))
        session.commit()
        yield session
