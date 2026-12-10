"""Supplier quotes: the raw webhook message and the structured quote extracted from it."""

from datetime import date, datetime
from enum import StrEnum

from pydantic import EmailStr, Field

from procurement_agent.models.enums import Currency, Unit
from procurement_agent.models.request import Incoterm, NonEmptyStr, StrictModel


class Attachment(StrictModel):
    name: str = NonEmptyStr
    content_type: str = "text/plain"
    text: str = ""  # extracted text of the attachment ("" when not readable)
    size: int = 0  # bytes
    note: str | None = None  # why it was not read (unsupported, too large, download failed…)


class WebhookPayload(StrictModel):
    """An inbound supplier message, shaped like an email-provider webhook."""

    from_email: EmailStr
    to: str
    subject: str
    body: str
    attachments: list[Attachment] = Field(default_factory=list)
    received_at: datetime
    # Real email (Phase 6): envelope recipient and threading headers, when known.
    recipient: str | None = None
    message_id: str | None = None
    in_reply_to: str | None = None


class QuoteStatus(StrEnum):
    VALID = "VALID"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"  # kept with its raw message, never dropped
    DECLINED = "DECLINED"  # the supplier answered that they will not quote (counts as replied)


class QuoteSource(StrEnum):
    EMAIL = "EMAIL"  # the supplier replied to our reply address
    FORWARDED = "FORWARDED"  # the buyer forwarded the supplier's email to the agent
    ENTERED = "ENTERED"  # the buyer added it on the case page (file or typed text)


class QuoteFlag(StrEnum):
    INCOMPLETE = "INCOMPLETE"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    INCOTERM_MISMATCH = "INCOTERM_MISMATCH"
    UNIT_MISMATCH = "UNIT_MISMATCH"
    EXPIRED = "EXPIRED"
    LATE = "LATE"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"  # the reply could not be read (comparison reason)
    UNGROUNDED_VALUE = "UNGROUNDED_VALUE"  # a price/cost not written in the email or attachments
    SUSPICIOUS_CONTENT = "SUSPICIOUS_CONTENT"  # text that addresses the AI (possible injection)
    DECLINED = "DECLINED"  # the supplier declined to quote (comparison reason)


class QuoteIssue(StrictModel):
    flag: QuoteFlag
    detail: str


class CostKind(StrEnum):
    FREIGHT = "FREIGHT"
    TOOLING = "TOOLING"
    OTHER = "OTHER"


class CostLine(StrictModel):
    kind: CostKind
    description: str
    amount: float = Field(ge=0)


class QuotedItem(StrictModel):
    """One RFQ item as quoted. `price` is as written; it applies to `price_per_quantity` units."""

    rfq_item: int = Field(ge=1)  # 1-based position in the RFQ's items
    description: str | None = None
    quantity: float | None = Field(default=None, gt=0)
    unit: Unit | None = None
    unit_raw: str | None = None
    price: float | None = Field(default=None, ge=0)
    price_per_quantity: float = Field(default=1, gt=0)  # e.g. 100 for "per 100 units"

    @property
    def unit_price(self) -> float | None:
        return None if self.price is None else self.price / self.price_per_quantity

    @property
    def line_total(self) -> float | None:
        if self.unit_price is None or self.quantity is None:
            return None
        return self.unit_price * self.quantity


class Quote(StrictModel):
    quote_id: str = NonEmptyStr
    rfq_id: str = NonEmptyStr
    supplier_id: str = NonEmptyStr
    received_at: datetime
    payload: WebhookPayload  # the raw message, always kept
    status: QuoteStatus
    items: list[QuotedItem] = Field(default_factory=list)
    currency: Currency | None = None
    currency_raw: str | None = None
    incoterm: Incoterm | None = None
    lead_time_days: int | None = Field(default=None, ge=0)
    valid_until: date | None = None
    payment_terms: str | None = None
    cost_lines: list[CostLine] = Field(default_factory=list)
    notes: str | None = None
    issues: list[QuoteIssue] = Field(default_factory=list)  # set by rules/quote_flags.py
    error: str | None = None  # why extraction failed
    source: QuoteSource = QuoteSource.EMAIL
    added_by: str | None = None  # who brought it in (FORWARDED / ENTERED)
