"""What the LLM returns when reading a supplier reply. Same convention as ExtractedRequest:
every field required, "" = not stated, numbers and dates as raw text (code parses them)."""

from pydantic import BaseModel

from procurement_agent.models.quote import CostKind


class ExtractedQuotedItem(BaseModel):
    rfq_item: int  # number of the RFQ item this price is for (1-based)
    quantity: str
    unit_text: str
    price: str
    price_per_quantity: str  # "10" if the price is for 10 units; "" if per single unit


class ExtractedCost(BaseModel):
    kind: CostKind
    description: str
    amount: str


class ExtractedQuote(BaseModel):
    items: list[ExtractedQuotedItem]
    currency: str
    incoterm_rule: str
    incoterm_place: str
    lead_time_days: str
    valid_until: str
    payment_terms: str
    cost_lines: list[ExtractedCost]
    notes: str
