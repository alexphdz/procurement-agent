import json
import os
import re
from enum import StrEnum
from pathlib import Path

from pydantic import Field, model_validator

from procurement_agent.models import Currency, IncotermRule
from procurement_agent.models.comparison import ReportFormat
from procurement_agent.models.request import NonEmptyStr, StrictModel

DEFAULT_BUYER_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "buyer.json"


class ComparisonWeights(StrictModel):
    price: float = Field(ge=0, le=1)
    lead_time: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _add_up_to_one(self) -> "ComparisonWeights":
        if abs(self.price + self.lead_time - 1) > 1e-9:
            raise ValueError("comparison_weights must add up to 1")
        return self


class EmailMode(StrEnum):
    SIMULATED = "simulated"  # outbox files only, no network (tests, offline sandbox)
    MAILGUN = "mailgun"  # real delivery through the Mailgun API


class EmailSettings(StrictModel):
    """Our email addresses and the test-phase safety rails. See docs/email-setup.md."""

    mode: EmailMode = EmailMode.SIMULATED  # overridden by PROCURE_EMAIL_MODE in .env
    address_domain: str = NonEmptyStr
    address_prefix: str = NonEmptyStr  # all our addresses start with it (shared Mailgun route)
    buyer_mailbox: str = NonEmptyStr  # local part of the buyer's address, e.g. pa-alexis
    buyer_display_name: str = NonEmptyStr
    # Test phase: real emails may only go to these addresses.
    allowed_recipients: list[str] = Field(default_factory=list)
    # Who may start a purchase request by emailing the buyer address: addresses or "@domain".
    allowed_requesters: list[str] = Field(default_factory=list)
    # The buyer's own mailboxes: only their forwards are read as supplier quotes (V1-01).
    buyer_addresses: list[str] = Field(default_factory=list)
    # Test phase: fictitious suppliers' emails are replaced by these inboxes (stable rule).
    test_supplier_inboxes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> "EmailSettings":
        if not self.buyer_mailbox.startswith(self.address_prefix):
            raise ValueError("buyer_mailbox must start with address_prefix")
        missing = sorted(set(self.test_supplier_inboxes) - set(self.allowed_recipients))
        if missing:
            raise ValueError(f"test_supplier_inboxes must be allowed recipients: {missing}")
        return self


class NotificationSettings(StrictModel):
    """Emails to the company's members when a case needs them (V1-05)."""

    enabled: bool = True
    events: dict[str, bool] = Field(default_factory=dict)  # overrides of notify.DEFAULT_EVENTS
    extra_to: list[str] = Field(default_factory=list)  # more addresses (e.g. a shared inbox)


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
    comparison_weights: ComparisonWeights = ComparisonWeights(price=0.7, lead_time=0.3)
    # Report files produced for each final comparison (same content in every format).
    comparison_formats: list[ReportFormat] = Field(default=[ReportFormat.XLSX], min_length=1)
    purchase_order_formats: list[ReportFormat] = Field(default=[ReportFormat.PDF], min_length=1)
    # How often `procure serve` checks RFQ response deadlines.
    deadline_check_minutes: int = Field(default=15, gt=0)
    email: EmailSettings
    notifications: NotificationSettings = Field(default_factory=NotificationSettings)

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
    """Load the config; PROCURE_EMAIL_MODE (from .env) overrides email.mode, so the repo stays
    'simulated' and real sending is switched on locally."""
    from dotenv import load_dotenv

    load_dotenv()
    data = json.loads(path.read_text(encoding="utf-8"))
    if path == DEFAULT_BUYER_CONFIG_PATH:
        data = _company_settings(data)
    mode = os.environ.get("PROCURE_EMAIL_MODE", "").strip()
    if mode:
        data.setdefault("email", {})["mode"] = mode
    return BuyerConfig.model_validate(data)


def _company_settings(data: dict) -> dict:
    """The current company's settings (V1-04): its saved settings (else the file's), its name,
    its inbound mailbox, and its members' emails as trusted buyer addresses."""
    from procurement_agent.accounts import open_accounts
    from procurement_agent.tenancy import current_organization

    accounts = open_accounts()
    org = accounts.organization(current_organization())
    if org is None:
        return data
    custom = bool(org.settings)
    data = json.loads(json.dumps(org.settings or data))
    email = data.setdefault("email", {})
    data["company_name"] = org.name
    if not custom:
        email["buyer_display_name"] = org.name
    if org.mailbox:
        email["buyer_mailbox"] = org.mailbox
    members = [m.email for m in accounts.members(org.id) if m.active]
    email["buyer_addresses"] = sorted({*email.get("buyer_addresses", []), *members})
    return data
