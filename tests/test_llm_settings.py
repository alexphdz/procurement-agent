import pytest

from procurement_agent.llm import client
from procurement_agent.llm.client import LLMConfigError, max_tokens, model_name


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch):
    monkeypatch.setattr(client, "load_dotenv", lambda: None)  # only the test's environment


def test_settings_come_from_the_environment():
    assert model_name() == "test-model"
    assert max_tokens() == 1000


def test_missing_model_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("PROCURE_LLM_MODEL")
    with pytest.raises(LLMConfigError, match="PROCURE_LLM_MODEL"):
        model_name()


@pytest.mark.parametrize("value", ["", "abc", "0", "-5", "1.5"])
def test_invalid_max_tokens_is_a_clear_error(monkeypatch, value):
    monkeypatch.setenv("PROCURE_LLM_MAX_TOKENS", value)
    with pytest.raises(LLMConfigError, match="PROCURE_LLM_MAX_TOKENS"):
        max_tokens()
