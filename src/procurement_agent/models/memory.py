"""Purchase memory (Phase 20): one price of one item, from a quote, a PO or an import."""

from datetime import date
from typing import Literal

from pydantic import BaseModel


class PriceRecord(BaseModel):
    source: Literal["quote", "po", "import", "demo"]
    source_ref: str  # unique per organization: quote/PO/import reference + item
    case_id: str | None = None
    supplier_id: str | None = None
    supplier_name: str
    description: str
    specifications: str = ""
    quantity: float | None = None
    unit: str  # canonical unit when known (BOX, KG…), else as written (upper case)
    unit_price: float
    currency: str
    at: date
    awarded: bool = False  # bought (PO / import) vs only quoted

    def text(self) -> str:
        """What is embedded: the item as a buyer would describe it."""
        return f"{self.description}. {self.specifications}".strip(". ")
