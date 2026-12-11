"""The chat history (runtime/chat.json): one buyer, small, rewritten under a file lock."""

import fcntl
import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from procurement_agent.models.chat import ChatMessage, Proposal, ProposalStatus
from procurement_agent.models.rfq import utc_now
from procurement_agent.store import CaseStore

NEW_CONVERSATION = "New conversation"  # a system line: the buyer started over here
RECENT = 500  # messages read to rebuild a conversation


def conversation(messages: list[ChatMessage], focus: str | None) -> list[ChatMessage]:
    """One conversation: the messages about this case (or about all cases, focus None) since the
    buyer last started a new one. Talk about other cases never leaks into it."""
    thread = [m for m in messages if m.focus == focus]
    starts = [i for i, m in enumerate(thread) if m.role == "system" and m.text == NEW_CONVERSATION]
    return thread[starts[-1] + 1 :] if starts else thread


def focus_of(messages: list[ChatMessage], proposal_id: str) -> str | None:
    """The conversation a card was shown in (its result is posted there)."""
    return next((m.focus for m in messages if m.proposal and m.proposal.id == proposal_id), None)


class ChatStore:
    def __init__(self, store: CaseStore):
        self.path = store.root / "chat.json"
        self.thinking_path = store.root / "chat.thinking"

    @contextmanager
    def _locked(self) -> Iterator[list[ChatMessage]]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with (self.path.parent / "chat.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                messages = self._read()
                yield messages
                self.path.write_text(
                    json.dumps(
                        [m.model_dump(mode="json") for m in messages], indent=1, ensure_ascii=False
                    ),
                    "utf-8",
                )
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _read(self) -> list[ChatMessage]:
        if not self.path.exists():
            return []
        return [ChatMessage.model_validate(m) for m in json.loads(self.path.read_text("utf-8"))]

    def messages(self, limit: int | None = None) -> list[ChatMessage]:
        messages = self._read()
        return messages[-limit:] if limit else messages

    def add(
        self, role: str, text: str = "", focus: str | None = None, proposal: Proposal | None = None
    ) -> ChatMessage:
        message = ChatMessage(
            id=uuid.uuid4().hex[:10],
            at=utc_now(),
            role=role,
            text=text,
            focus=focus,
            proposal=proposal,
        )
        with self._locked() as messages:
            messages.append(message)
        return message

    def proposal(self, proposal_id: str) -> Proposal | None:
        return next(
            (m.proposal for m in self._read() if m.proposal and m.proposal.id == proposal_id), None
        )

    def set_status(self, proposal_id: str, status: ProposalStatus, result: str = "") -> None:
        with self._locked() as messages:
            for message in messages:
                if message.proposal and message.proposal.id == proposal_id:
                    message.proposal.status = status
                    message.proposal.result = result or message.proposal.result

    def set_decided(self, proposal_id: str, decided: dict) -> None:
        with self._locked() as messages:
            for message in messages:
                if message.proposal and message.proposal.id == proposal_id:
                    message.proposal.decided = decided

    # "The agent is thinking" marker for the UI.
    def set_thinking(self, on: bool) -> None:
        if on:
            self.thinking_path.parent.mkdir(parents=True, exist_ok=True)
            self.thinking_path.touch()
        else:
            self.thinking_path.unlink(missing_ok=True)

    def thinking(self) -> bool:
        return self.thinking_path.exists()
