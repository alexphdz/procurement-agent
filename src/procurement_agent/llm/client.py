"""The ONLY module that calls the Claude API. Everything else receives an LLM via injection."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, TypeVar

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

# Change here to upgrade the model (e.g. "claude-opus-5-5").
MODEL = "claude-haiku-5-5"
MAX_TOKENS = 16000
PROMPTS_DIR = Path(__file__).parent / "prompts"

T = TypeVar("T", bound=BaseModel)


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
    def __init__(self, model: str = MODEL):
        load_dotenv()  # reads ANTHROPIC_API_KEY from .env
        self.client = anthropic.Anthropic()
        self.model = model

    def extract(self, system_prompt: str, user_text: str, output_model: type[T]) -> T:
        """One structured-output call: the response is validated against `output_model`."""
        try:
            response = self.client.messages.parse(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system_prompt,
                messages=[{"role": "user", "content": user_text}],
                output_format=output_model,
            )
        except ValidationError as error:
            raise LLMOutputError(f"Output does not match {output_model.__name__}") from error

        if response.stop_reason in ("refusal", "max_tokens"):
            raise LLMOutputError(f"Model stopped with stop_reason={response.stop_reason}")
        if response.parsed_output is None:
            raise LLMOutputError("Model returned no structured output")
        return response.parsed_output

    def run_turn(self, system_prompt: str, messages: list[dict], tools: list[dict]) -> LLMTurn:
        """One request with tools. The caller runs the tools and loops."""
        response = self.client.messages.create(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=system_prompt,
            messages=messages,
            tools=tools,
        )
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
