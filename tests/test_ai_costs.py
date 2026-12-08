"""Phase 10: every LLM call is recorded with tokens, latency and cost, tagged by purpose/case."""

import json
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from procurement_agent.llm.client import ClaudeLLM, LLMOutputError
from procurement_agent.llm.usage import (
    UsageLog,
    cost_usd,
    link_scope_to_case,
    load_prices,
    summarize,
    usage_scope,
)


@pytest.fixture
def log(tmp_path):
    return UsageLog(tmp_path / "usage.jsonl")


def _usage(input_tokens=1000, output_tokens=500, cache_read=0, cache_write=0):
    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=cache_write,
    )


# --- Prices --------------------------------------------------------------------------------------


def test_prices_come_from_config():
    prices = load_prices()
    assert prices["claude-haiku-5-5"]["input"] == 0.10


def test_cost_per_million_tokens():
    cost, estimated = cost_usd("claude-opus-5-5", _usage(1_000_000, 100_000), load_prices())
    assert cost == pytest.approx(4.00 + 2.00) and not estimated


def test_cache_tokens_without_a_price_are_estimated_at_the_input_price():
    cost, estimated = cost_usd(
        "claude-haiku-5-5", _usage(0, 0, cache_read=1_000_000), load_prices()
    )
    assert cost == pytest.approx(0.10) and estimated


def test_unknown_model_has_no_cost_not_a_guess():
    assert cost_usd("claude-unknown-9", _usage(), load_prices()) == (None, False)


# --- Capture in the client -----------------------------------------------------------------------


class Out(BaseModel):
    answer: str


class FakeMessages:
    def __init__(self, stop_reason="end_turn"):
        self.parsed, self.stop_reason = Out(answer="ok"), stop_reason

    def parse(self, **kwargs):
        return SimpleNamespace(
            parsed_output=self.parsed,
            stop_reason=self.stop_reason,
            usage=_usage(),
            _request_id="req_1",
        )

    def create(self, **kwargs):
        return SimpleNamespace(
            content=[], stop_reason="end_turn", usage=_usage(2000, 100), _request_id="req_2"
        )


def _llm(log, messages=None):
    return ClaudeLLM(
        model="claude-haiku-5-5",
        max_output_tokens=100,
        usage_log=log,
        client=SimpleNamespace(messages=messages or FakeMessages()),
    )


def test_each_call_is_recorded_with_purpose_and_case(log):
    with usage_scope(purpose="quote_extraction", case_id="PR-1"):
        _llm(log).extract("system", "text", Out)
    record = log.read()[0]
    assert (record["purpose"], record["case_id"], record["model"]) == (
        "quote_extraction",
        "PR-1",
        "claude-haiku-5-5",
    )
    assert (record["input_tokens"], record["output_tokens"]) == (1000, 500)
    assert record["cost_usd"] == pytest.approx((1000 * 0.10 + 500 * 0.50) / 1_000_000)
    assert record["latency_ms"] >= 0 and record["request_id"] == "req_1"


def test_tool_turns_are_recorded_too(log):
    with usage_scope(purpose="rfq_agent", case_id="PR-1"):
        _llm(log).run_turn("system", [{"role": "user", "content": "hi"}], [])
    assert log.read()[0]["purpose"] == "rfq_agent"


def test_usage_is_recorded_even_when_the_output_is_rejected(log):
    with usage_scope(purpose="request_extraction"), pytest.raises(LLMOutputError):
        _llm(log, FakeMessages(stop_reason="max_tokens")).extract("s", "t", Out)
    assert len(log.read()) == 1


def test_calls_outside_a_scope_are_unattributed(log):
    _llm(log).extract("s", "t", Out)
    assert log.read()[0]["purpose"] == "unattributed"


def test_scope_is_linked_to_the_case_created_later(log):
    with usage_scope(purpose="request_extraction") as scope:
        _llm(log).extract("s", "t", Out)
        link_scope_to_case(log, scope, "PR-9")
    assert summarize(log.read(), case_id="PR-9")["calls"] == 1


# --- Summaries -----------------------------------------------------------------------------------


def test_summary_by_purpose_and_model(log):
    with usage_scope(purpose="request_extraction", case_id="A"):
        _llm(log).extract("s", "t", Out)
    with usage_scope(purpose="rfq_agent", case_id="A"):
        _llm(log).run_turn("s", [], [])
    with usage_scope(purpose="rfq_agent", case_id="B"):
        _llm(log).run_turn("s", [], [])

    total = summarize(log.read())
    case_a = summarize(log.read(), case_id="A")
    assert total["calls"] == 3 and case_a["calls"] == 2
    assert set(case_a["by_purpose"]) == {"request_extraction", "rfq_agent"}
    assert case_a["cost_usd"] == pytest.approx(
        sum(r["cost_usd"] for r in log.read() if r.get("case_id") == "A")
    )


def test_log_is_append_only_jsonl(log):
    with usage_scope(purpose="x"):
        _llm(log).extract("s", "t", Out)
        _llm(log).extract("s", "t", Out)
    lines = log.path.read_text().splitlines()
    assert len(lines) == 2 and all(json.loads(line)["type"] == "call" for line in lines)


def test_every_pipeline_call_site_is_tagged(tmp_path):
    """Intake extraction and each agent turn carry their purpose and case."""
    from datetime import date

    from test_pipeline import AGENT_TURNS, FakeLLM, _extracted

    from procurement_agent.config import load_buyer_config
    from procurement_agent.llm.usage import current_scope
    from procurement_agent.store import CaseStore
    from procurement_agent.workflow.pipeline import run_pipeline

    seen = []

    class TaggingLLM(FakeLLM):
        def extract(self, system_prompt, user_text, output_model):
            seen.append((current_scope().purpose, current_scope().case_id))
            return super().extract(system_prompt, user_text, output_model)

        def run_turn(self, system_prompt, messages, tools):
            seen.append((current_scope().purpose, current_scope().case_id))
            return super().run_turn(system_prompt, messages, tools)

    path = tmp_path / "request.txt"
    path.write_text("Need 40 boxes of gloves", encoding="utf-8")
    store = CaseStore(tmp_path / "runtime")
    run_pipeline(
        path,
        TaggingLLM(_extracted(), list(AGENT_TURNS)),
        store,
        load_buyer_config(),
        date(2026, 12, 4),
    )
    assert seen[0] == ("request_extraction", None)  # case ID not known yet: linked afterwards
    assert set(seen[1:]) == {("rfq_agent", "PR-26-9001")}
    links = [line for line in (store.root / "usage.jsonl").read_text().splitlines()]
    assert '"case_id": "PR-26-9001"' in links[0]
