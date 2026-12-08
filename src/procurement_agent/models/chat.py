"""Buyer chat (Phase 17): messages and action proposals confirmed by the buyer."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from procurement_agent.models.request import StrictModel


class ProposalStatus(StrEnum):
    PENDING = "PENDING"  # waiting for the buyer's Confirm
    CONFIRMED = "CONFIRMED"  # running
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"  # the draft changed after the card was shown


class Proposal(StrictModel):
    """A card in the chat. kind "action": something the agent proposes; "decision": a human
    gate (approve, choose, send) shown with code-built facts; "files": downloads."""

    id: str
    case_id: str
    action: str
    kind: Literal["action", "decision", "files"] = "action"
    params: dict[str, Any] = Field(default_factory=dict)
    summary: str  # what will happen, written by code
    facts: dict[str, Any] = Field(default_factory=dict)  # what the card shows (decisions, files)
    content_hash: str | None = None  # what the buyer decides on (decisions)
    decided: dict[str, Any] = Field(default_factory=dict)  # the buyer's input (supplier, reason…)
    status: ProposalStatus = ProposalStatus.PENDING
    result: str = ""


class ChatMessage(StrictModel):
    id: str
    at: datetime
    role: Literal["buyer", "agent", "system"]
    text: str = ""
    focus: str | None = None  # the case the buyer was looking at
    proposal: Proposal | None = None
