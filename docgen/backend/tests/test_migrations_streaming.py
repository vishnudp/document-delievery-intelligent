import httpx
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app import models  # noqa: F401
from app.db import Base
from app.llm.providers.ollama import OllamaProvider
from app.migrate import upgrade_to_head


def test_models_match_migrations(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    upgrade_to_head(eng)
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], diff


def test_stage1_database_is_upgraded_in_place(tmp_path):
    """A database made by the stage 1 delivery (create_all, no alembic_version) keeps its data."""
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE workspaces (id VARCHAR(36) PRIMARY KEY, name VARCHAR(120) NOT NULL, "
                          "platform VARCHAR(120) NOT NULL, description TEXT NOT NULL, releases JSON NOT NULL, "
                          "docs_site_url VARCHAR(500) NOT NULL, enabled_integrations JSON NOT NULL, "
                          "llm_policy JSON NOT NULL, created_by VARCHAR(120) NOT NULL, created_at DATETIME NOT NULL, "
                          "updated_at DATETIME NOT NULL)"))
        conn.execute(text("CREATE TABLE pipeline_runs (id VARCHAR(36) PRIMARY KEY, workspace_id VARCHAR(36) NOT NULL, "
                          "status VARCHAR(30) NOT NULL, created_at DATETIME NOT NULL)"))
        conn.execute(text("CREATE TABLE stage_runs (id VARCHAR(36) PRIMARY KEY, run_id VARCHAR(36) NOT NULL, "
                          "stage_no INTEGER NOT NULL, stage_key VARCHAR(60) NOT NULL, status VARCHAR(30) NOT NULL, "
                          "attempt INTEGER NOT NULL, model_override VARCHAR(80), output JSON, warnings JSON NOT NULL, "
                          "error TEXT, started_at DATETIME, completed_at DATETIME)"))
        conn.execute(text("CREATE TABLE audit_events (id VARCHAR(36) PRIMARY KEY, workspace_id VARCHAR(36), run_id VARCHAR(36), actor VARCHAR(120) NOT NULL, "
                          "action VARCHAR(80) NOT NULL, detail JSON NOT NULL, at DATETIME NOT NULL)"))
        conn.execute(text("INSERT INTO workspaces VALUES ('w1','Old','iGOT','', '[\"Q2\"]','https://x', '[]', '{}',"
                          "'u', '2026-01-01', '2026-01-01')"))
    upgrade_to_head(eng)
    insp = inspect(eng)
    assert "import_batches" in insp.get_table_names()
    assert {"inputs", "progress"} <= {c["name"] for c in insp.get_columns("stage_runs")}
    with eng.connect() as conn:
        assert conn.execute(text("SELECT name FROM workspaces")).scalar() == "Old"


@pytest.mark.asyncio
async def test_ollama_streaming_reports_token_counts():
    lines = b'{"message":{"content":"{\\"a\\""}}\n{"message":{"content":": 1}"}}\n{"done":true,"eval_count":2}\n'
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=lines))
    seen = []
    async with httpx.AsyncClient(transport=transport) as client:
        data = await OllamaProvider._stream(client, "http://x/api/chat", {}, seen.append)
    assert data["message"]["content"] == '{"a": 1}' and seen == [1, 2] and data["eval_count"] == 2
