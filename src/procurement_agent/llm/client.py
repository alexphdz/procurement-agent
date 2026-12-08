"""The ONLY module that calls the Claude API. Everything else receives an LLM via injection."""

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, TypeVar

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from procurement_agent.llm.usage import UsageLog, default_usage_log, record_call

# Model settings come from the environment (.env), never from code. See .env.example.
ENV_MODEL = "PROCURE_LLM_MODEL"
ENV_MAX_TOKENS = "PROCURE_LLM_MAX_TOKENS"
PROMPTS_DIR = Path(__file__).parent / "prompts"

T = TypeVar("T", bound=BaseModel)


class LLMConfigError(RuntimeError):
    """A required model setting is missing or invalid in the environment."""


def model_name() -> str:
    """The Claude model to use, from PROCURE_LLM_MODEL (e.g. claude-haiku-5-5)."""
    load_dotenv()
    value = os.environ.get(ENV_MODEL, "").strip()
    if not value:
        raise LLMConfigError(f"{ENV_MODEL} is not set: add it to .env (see .env.example)")
    return value


def max_tokens() -> int:
    """Max output tokens per call, from PROCURE_LLM_MAX_TOKENS (a positive integer)."""
    load_dotenv()
    raw = os.environ.get(ENV_MAX_TOKENS, "").strip()
    if not raw.isdigit() or int(raw) <= 0:
        raise LLMConfigError(
            f"{ENV_MAX_TOKENS} must be a positive integer, got {raw!r}: set it in .env"
        )
    return int(raw)


class LLMOutputError(RuntimeError):
    """The model did not return a valid structured output (refusal, truncation, bad schema)."""


@dataclass
class ToolCallRequest:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMTurn:
    """One model turn in a tool-use loop.

    `content` is the raw assistant content: it must be sent back unchanged in the next request
    (it may contain thinking blocks). `tool_calls` and `text` are the parts the agent reads.
    """

    content: list[Any]
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    text: str = ""
    stop_reason: str | None = None


class LLM(Protocol):
    def extract(self, system_prompt: str, user_text: str, output_model: type[T]) -> T: ...


class AgentLLM(Protocol):
    def run_turn(self, system_prompt: str, messages: list[dict], tools: list[dict]) -> LLMTurn: ...


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


class ClaudeLLM:
    def __init__(
        self,
        model: str | None = None,
        max_output_tokens: int | None = None,
        usage_log: UsageLog | None = None,
        client: Any = None,
    ):
        load_dotenv()  # reads ANTHROPIC_API_KEY and the model settings from .env
        self.client = client or anthropic.Anthropic()
        self.model = model or model_name()
        self.max_tokens = max_output_tokens or max_tokens()
        self.usage_log = usage_log or default_usage_log()

    def _record(self, response: Any, started: float) -> None:
        """Every response is recorded (tokens, latency, cost), even if its output is rejected."""
        latency_ms = (time.perf_counter() - started) * 1000
        record_call(
            self.usage_log,
            self.model,
            response.usage,
            latency_ms,
            getattr(response, "_request_id", None),
        )

    def extract(self, system_prompt: str, user_text: str, output_model: type[T]) -> T:
        """One structured-output call: the response is validated against `output_model`."""
        started = time.perf_counter()
        try:
            response = self.client.messages.parse(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system_prompt,
                messages=[{"role": "user", "content": user_text}],
                output_format=output_model,
            )
        except ValidationError as error:
            raise LLMOutputError(f"Output does not match {output_model.__name__}") from error

        self._record(response, started)
        if response.stop_reason in ("refusal", "max_tokens"):
            raise LLMOutputError(f"Model stopped with stop_reason={response.stop_reason}")
        if response.parsed_output is None:
            raise LLMOutputError("Model returned no structured output")
        return response.parsed_output

    def run_turn(self, system_prompt: str, messages: list[dict], tools: list[dict]) -> LLMTurn:
        """One request with tools. The caller runs the tools and loops."""
        started = time.perf_counter()
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system_prompt,
            messages=messages,
            tools=tools,
        )
        self._record(response, started)
        if response.stop_reason in ("refusal", "max_tokens"):
            raise LLMOutputError(f"Model stopped with stop_reason={response.stop_reason}")
        return LLMTurn(
            content=response.content,
            tool_calls=[
                ToolCallRequest(id=b.id, name=b.name, input=b.input)
                for b in response.content
                if b.type == "tool_use"
            ],
            text="".join(b.text for b in response.content if b.type == "text"),
            stop_reason=response.stop_reason,
        )
