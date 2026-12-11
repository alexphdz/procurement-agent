"""The chat agent (Phase 17): a tool-use loop like the RFQ agent, with read tools and propose
tools only. It answers the buyer; actions become proposal cards the buyer confirms."""

import json
from datetime import date, timedelta

from procurement_agent.chat.store import RECENT, conversation
from procurement_agent.chat.tools import api_tools, execute_chat_tool
from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import AgentLLM, load_prompt
from procurement_agent.llm.usage import usage_scope
from procurement_agent.models.chat import ChatMessage
from procurement_agent.models.rfq import utc_now
from procurement_agent.store import CaseStore

MAX_STEPS = 8
HISTORY = 12  # previous messages of the same conversation given as context
STALE = timedelta(hours=6)  # older messages are a past conversation, not context


def run_chat_turn(
    text: str,
    focus: str | None,
    llm: AgentLLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
) -> str:
    chat = store.chat()
    since = utc_now() - STALE
    history = [m for m in conversation(chat.messages(RECENT), focus) if m.at >= since]
    history = history[-HISTORY:]
    chat.add("buyer", text, focus=focus)
    context = f"(Today: {today}." + (
        f" The buyer is looking at case {focus}.)" if focus else " The buyer is on the board.)"
    )
    messages = _history_messages(history) + [{"role": "user", "content": f"{context}\n{text}"}]
    messages = _alternating(messages)
    answer = ""
    for _ in range(MAX_STEPS):
        with usage_scope(purpose="chat", case_id=focus):
            turn = llm.run_turn(load_prompt("chat_agent"), messages, api_tools())
        if not turn.tool_calls:
            answer = turn.text.strip()
            break
        messages.append({"role": "assistant", "content": turn.content})
        results = []
        for call in turn.tool_calls:
            outcome = execute_chat_tool(call.name, call.input, store, config, today, chat, focus)
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "is_error": outcome.is_error,
                    "content": outcome.output
                    if outcome.is_error
                    else json.dumps(outcome.output, default=str, ensure_ascii=False),
                }
            )
        messages.append({"role": "user", "content": results})
    else:
        answer = "I could not finish that. Please ask again more specifically."
    chat.add("agent", answer or "(no answer)", focus=focus)
    return answer


def _history_messages(history: list[ChatMessage]) -> list[dict]:
    out = []
    for message in history:
        if message.role == "buyer":
            out.append({"role": "user", "content": message.text})
        elif message.proposal:
            p = message.proposal
            out.append(
                {
                    "role": "assistant",
                    "content": f"[Card shown to the buyer ({p.kind} {p.action}) for "
                    f"{p.case_id}: {p.summary} — status {p.status}]",
                }
            )
        elif message.text:
            out.append({"role": "assistant", "content": message.text})
    return out


def _alternating(messages: list[dict]) -> list[dict]:
    """The API needs user/assistant turns alternating and starting with the user."""
    merged: list[dict] = []
    for message in messages:
        if merged and merged[-1]["role"] == message["role"]:
            merged[-1] = {
                "role": message["role"],
                "content": f"{merged[-1]['content']}\n{message['content']}",
            }
        else:
            merged.append(dict(message))
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    return merged
