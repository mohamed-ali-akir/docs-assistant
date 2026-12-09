"""Application FastAPI."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from docs_assistant.config import get_settings
from docs_assistant.providers.ollama import ollama_status
from docs_assistant.storage.db import database_status

app = FastAPI(title="DocsAssistant", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Health(BaseModel):
    status: str
    database: str
    llm: str


@app.get("/health")
def health() -> Health:
    database = database_status()
    llm = "ok (fake)" if get_settings().provider == "fake" else ollama_status()
    status = "ok" if database == "ok" and llm.startswith("ok") else "degraded"
    return Health(status=status, database=database, llm=llm)
