import pytest
from fastapi.testclient import TestClient

from docs_assistant.api.app import app


@pytest.mark.db
def test_health_reports_database_and_llm() -> None:
    body = TestClient(app).get("/health").json()
    assert body == {"status": "ok", "database": "ok", "llm": "ok (fake)"}
