import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from docs_assistant.storage import models  # noqa: F401  (enregistre les tables)
from docs_assistant.storage.db import Base, get_engine

pytestmark = pytest.mark.db


def test_models_match_migrations() -> None:
    """Une table modifiée sans migration (ou l'inverse) fait échouer ce test."""
    with get_engine().connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
