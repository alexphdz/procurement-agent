import pytest

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.mail.addresses import (
    base_address,
    buyer_address,
    effective_supplier_email,
    new_reply_token,
    parse_recipient,
    reply_address,
)
from procurement_agent.tools.suppliers import load_suppliers

SETTINGS = load_buyer_config().email


def test_buyer_and_reply_addresses():
    assert buyer_address(SETTINGS) == "pa-alexis@quoly.app"
    assert reply_address(SETTINGS, "abc234") == "pa-alexis+abc234@quoly.app"


def test_tokens_are_random_and_unambiguous():
    tokens = {new_reply_token() for _ in range(200)}
    assert len(tokens) == 200
    assert all(len(t) == 10 and not set(t) & set("lo01") for t in tokens)


@pytest.mark.parametrize(
    ("address", "parsed"),
    [
        ("pa-alexis+abc234@quoly.app", ("pa-alexis", "abc234")),
        ("PA-Alexis@Quoly.app", ("pa-alexis", None)),
        ("rfq-qa-123@quoly.app", None),  # Quoly's, not ours
        ("pa-alexis@other.com", None),
        ("not an address", None),
    ],
)
def test_parse_recipient(address, parsed):
    assert parse_recipient(address, SETTINGS) == parsed


def test_base_address_ignores_plus_tags():
    assert base_address("CodeAndAlex+sup1@Gmail.com") == "codeandalex@gmail.com"


def test_test_inboxes_replace_fictitious_suppliers_stably():
    suppliers = load_suppliers()
    ids = [s.id for s in suppliers]
    first = {s.id: effective_supplier_email(s, ids, SETTINGS) for s in suppliers}
    again = {s.id: effective_supplier_email(s, ids, SETTINGS) for s in suppliers}
    assert first == again
    assert set(first.values()) == set(SETTINGS.test_supplier_inboxes)


def test_without_test_inboxes_the_real_supplier_email_is_used():
    settings = SETTINGS.model_copy(update={"test_supplier_inboxes": []})
    supplier = load_suppliers()[0]
    assert effective_supplier_email(supplier, [supplier.id], settings) == supplier.email


def test_email_mode_can_be_switched_by_env(monkeypatch):
    monkeypatch.setenv("PROCURE_EMAIL_MODE", "mailgun")
    assert load_buyer_config().email.mode == "mailgun"


@pytest.mark.parametrize(
    "change",
    [
        {"buyer_mailbox": "alexis"},  # missing the pa- prefix
        {"test_supplier_inboxes": ["someone@else.com"]},  # not an allowed recipient
    ],
)
def test_invalid_email_settings_are_rejected(change):
    data = load_buyer_config().model_dump(mode="json")
    data["email"] |= change
    with pytest.raises(ValueError):
        BuyerConfig.model_validate(data)
