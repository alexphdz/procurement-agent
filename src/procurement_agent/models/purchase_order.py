"""Supplier selection (human) and the purchase order (content by code, cover text by the LLM)."""

import hashlib
import json
from datetime import date, datetime

from pydantic import BaseModel, EmailStr, Field

from procurement_agent.models.enums import Unit
from procurement_agent.models.quote import CostLine, QuoteIssue
from procurement_agent.models.request import NonEmptyStr, StrictModel


def content_hash(model: BaseModel, exclude: set[str]) -> str:
    """SHA-256 of a document's content. Approvals are bound to this exact content."""
    content = model.model_dump(mode="json", exclude=exclude)
    canonical = json.dumps(content, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SupplierSelection(StrictModel):
    """The buyer's choice from the final comparison. Human only."""

    supplier_id: str = NonEmptyStr
    quote_id: str = NonEmptyStr
    rank: int | None  # None when the chosen quote was not comparable
    selected_by: str = NonEmptyStr
    selected_at: datetime
    reason: str | None = None  # required when the choice is not rank 1


class PoLine(StrictModel):
    rfq_item: int = Field(ge=1)
    description: str = NonEmptyStr
    quantity: float = Field(gt=0)  # from the RFQ
    unit: Unit | None
    unit_price: float = Field(ge=0)  # from the selected quote
    line_total: float = Field(ge=0)


class PurchaseOrder(StrictModel):
    """One PO version. Everything except message_body comes from code."""

    po_number: str = NonEmptyStr
    case_id: str = NonEmptyStr
    supplier_id: str = NonEmptyStr
    supplier_name: str = NonEmptyStr
    supplier_email: EmailStr
    quote_id: str = NonEmptyStr
    lines: list[PoLine] = Field(min_length=1)
    extra_costs: list[CostLine] = Field(default_factory=list)
    subtotal: float = Field(ge=0)
    total: float = Field(ge=0)
    currency: str = NonEmptyStr
    incoterm: str | None = None
    lead_time_days: int | None = None
    payment_terms: str | None = None
    required_by: date | None = None
    delivery_site: str = NonEmptyStr
    cost_center: str | None = None
    # Why the selected quote was not comparable (shown to the approver), if it was not.
    warnings: list[QuoteIssue] = Field(default_factory=list)
    message_body: str = NonEmptyStr
    author: str = NonEmptyStr  # "system" or the human editor; not part of the content

    def content_hash(self) -> str:
        return content_hash(self, exclude={"author"})


class PoCoverMessage(BaseModel):
    """What the LLM returns: only the cover text of the PO email."""

    body: str
