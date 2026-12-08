"""Questions to the requester for an incomplete request (Phase 16)."""

import hashlib
import json
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from procurement_agent.models.request import StrictModel


class QuestionStatus(StrEnum):
    DRAFT = "DRAFT"  # waiting for the buyer's approval
    SENT = "SENT"  # waiting for the requester's answer
    ANSWERED = "ANSWERED"


class QuestionsDraft(BaseModel):
    """What the LLM writes; the list of questions is appended by code."""

    subject: str
    intro: str  # greeting + one sentence
    closing: str  # thanks + signature as the purchasing team
    # The given items phrased as short questions in the email's language, same count and order
    # (code falls back to the original items if they do not match).
    needed: list[str] = Field(default_factory=list)
    optional: list[str] = Field(default_factory=list)  # "" for an item that repeats a needed one


class RequesterQuestions(StrictModel):
    drafted_at: datetime
    to: str | None = None  # requester email (None: the buyer must provide it)
    subject: str
    body: str
    needed: list[str]
    optional: list[str] = Field(default_factory=list)
    status: QuestionStatus = QuestionStatus.DRAFT
    approved_by: str | None = None
    approved_hash: str | None = None
    sent_at: datetime | None = None
    token: str | None = None  # reply address token
    answered_at: datetime | None = None
    answered_by: str | None = None

    def content_hash(self) -> str:
        """What the buyer approves: recipient, subject and text."""
        data = json.dumps([self.to, self.subject, self.body], ensure_ascii=False)
        return hashlib.sha256(data.encode()).hexdigest()
