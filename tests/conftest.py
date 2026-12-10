"""Shared test setup: model settings come from the environment, so tests set them explicitly.
No test calls the real API (every LLM in tests is a fake)."""

import os
import tempfile

import pytest

# Also during collection (modules that read the config at import): never the real database or
# the real runtime/ folder, whatever the local .env says.
os.environ["DATABASE_URL"] = ""
os.environ["PROCURE_RUNTIME_DIR"] = tempfile.mkdtemp(prefix="procure-tests-")


@pytest.fixture(autouse=True)
def llm_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("PROCURE_LLM_MODEL", "test-model")
    monkeypatch.setenv("PROCURE_LLM_MAX_TOKENS", "1000")
    # Tests never send real email, whatever the local .env says.
    monkeypatch.setenv("PROCURE_EMAIL_MODE", "simulated")
    # Nothing a test does may touch the real runtime/ folder (usage log, added suppliers…).
    monkeypatch.setenv("PROCURE_RUNTIME_DIR", str(tmp_path / "runtime-env"))
    # Tests never touch the real database, even if .env sets DATABASE_URL (empty = files;
    # load_dotenv does not override a variable that is already set).
    monkeypatch.setenv("DATABASE_URL", "")
    # Purchase memory: deterministic fake embeddings, never AWS.
    monkeypatch.setenv("PROCURE_EMBEDDINGS", "fake")
    from procurement_agent.memory.embeddings import default_embedder

    default_embedder.cache_clear()
