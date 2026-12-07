"""Addresses on our domain and test inboxes. Pure functions: no network."""

import re
import secrets

from procurement_agent.config import EmailSettings
from procurement_agent.models import Supplier

TOKEN_ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"  # no look-alikes (l/1, o/0)
TOKEN_LENGTH = 10


def buyer_address(settings: EmailSettings) -> str:
    return f"{settings.buyer_mailbox}@{settings.address_domain}"


def new_reply_token() -> str:
    return "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(TOKEN_LENGTH))


def reply_address(settings: EmailSettings, token: str) -> str:
    """Per-RFQ, per-supplier reply address: pa-alexis+<token>@quoly.app."""
    return f"{settings.buyer_mailbox}+{token}@{settings.address_domain}"


def parse_recipient(address: str, settings: EmailSettings) -> tuple[str, str | None] | None:
    """'pa-alexis+abc123@quoly.app' → ('pa-alexis', 'abc123'). Not one of ours → None."""
    match = re.fullmatch(r"([^@+\s]+)(?:\+([^@\s]+))?@([^@\s]+)", address.strip().casefold())
    if match is None:
        return None
    mailbox, token, domain = match.groups()
    if domain != settings.address_domain.casefold():
        return None
    if not mailbox.startswith(settings.address_prefix.casefold()):
        return None
    return mailbox, token


def base_address(address: str) -> str:
    """Lower-case, without a '+tag' in the local part: you+sup1@gmail.com → you@gmail.com."""
    local, _, domain = address.strip().casefold().partition("@")
    return f"{local.split('+', 1)[0]}@{domain}"


def effective_supplier_email(
    supplier: Supplier, all_supplier_ids: list[str], settings: EmailSettings
) -> str:
    """The address actually used for a supplier. In the test phase the fictitious suppliers are
    replaced by test inboxes, assigned by a stable rule (sorted supplier IDs, round robin)."""
    inboxes = settings.test_supplier_inboxes
    if not inboxes:
        return str(supplier.email)
    index = sorted(all_supplier_ids).index(supplier.id)
    return inboxes[index % len(inboxes)]
