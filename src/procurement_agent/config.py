import json
import re
from pathlib import Path

from pydantic import Field, model_validator

from procurement_agent.models import Currency, IncotermRule
from procurement_agent.models.request import NonEmptyStr, StrictModel

DEFAULT_BUYER_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "buyer.json"


class BuyerConfig(StrictModel):
    """Buyer-side settings used to build RFQs. Never taken from the LLM."""

    company_name: str = NonEmptyStr
    # Site city (the part before " / " in a delivery site) → ISO-2 country.
    sites: dict[str, str]
    currency_by_country: dict[str, Currency]
    default_incoterm_rule: IncotermRule
    rfq_response_days: int = Field(gt=0)
    min_suppliers_per_rfq: int = Field(ge=1)
    max_suppliers_per_rfq: int = Field(ge=1)
    # Valid quotes needed to compare once the response deadline has passed.
    min_quotes: int = Field(default=2, ge=1)

    @model_validator(mode="after")
    def _consistent(self) -> "BuyerConfig":
        if self.min_suppliers_per_rfq > self.max_suppliers_per_rfq:
            raise ValueError("min_suppliers_per_rfq must be <= max_suppliers_per_rfq")
        missing = sorted(set(self.sites.values()) - set(self.currency_by_country))
        if missing:
            raise ValueError(f"No currency configured for site countries: {missing}")
        return self

    def site_country(self, delivery_site: str | None) -> str | None:
        """Country of the one known site city named in the text ('planta de Monterrey' → 'MX').

        No known city, or several different ones → None (never guessed).
        """
        if not delivery_site:
            return None
        words = _words(delivery_site)
        matches = [city for city in self.sites if _words(city) <= words]
        return self.sites[matches[0]] if len(matches) == 1 else None


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))


def load_buyer_config(path: Path = DEFAULT_BUYER_CONFIG_PATH) -> BuyerConfig:
    return BuyerConfig.model_validate(json.loads(path.read_text(encoding="utf-8")))
