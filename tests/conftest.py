"""Shared test setup: model settings come from the environment, so tests set them explicitly.
No test calls the real API (every LLM in tests is a fake)."""

import pytest


@pytest.fixture(autouse=True)
def llm_settings(monkeypatch):
    monkeypatch.setenv("PROCURE_LLM_MODEL", "test-model")
    monkeypatch.setenv("PROCURE_LLM_MAX_TOKENS", "1000")
    # Tests never send real email, whatever the local .env says.
    monkeypatch.setenv("PROCURE_EMAIL_MODE", "simulated")
