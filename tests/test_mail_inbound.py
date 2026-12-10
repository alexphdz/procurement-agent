"""Phase 6 inbound: Mailgun webhook (signature, replay, not ours, dedup, inbox), token matching."""

import hashlib
import hmac
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

from procurement_agent.config import load_buyer_config
from procurement_agent.mail.inbound import InvalidSignature, verify_mailgun_signature
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.quote_extraction import ExtractedQuote, ExtractedQuotedItem
from procurement_agent.models.rfq import Case
from procurement_agent.server import create_app
from procurement_agent.store import CaseStore
from procurement_agent.tools.registry import ToolContext, execute
from procurement_agent.tools.rfq import start_rfq_drafting
from procurement_agent.workflow.pipeline import approve_and_send

KEY = "test-signing-key"
TOKEN_026 = "abcdefgh23"  # reply token given to SUP-026


def _sign(timestamp: str, token: str, key: str = KEY) -> str:
    return hmac.new(key.encode(), f"{timestamp}{token}".encode(), hashlib.sha256).hexdigest()


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def extract(self, system_prompt, user_text, output_model):
        self.calls += 1
        self.last_text = user_text
        return ExtractedQuote(
            declined=False,
            items=[
                ExtractedQuotedItem(
                    rfq_item=1, quantity="", unit_text="", price="250", price_per_quantity=""
                )
            ],
            currency="MXN",
            incoterm_rule="DAP",
            incoterm_place="Monterrey / Plant 02",
            lead_time_days="5",
            valid_until="",
            valid_days="",
            payment_terms="30 días",
            cost_lines=[],
            notes="",
        )


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


@pytest.fixture
def config():
    return load_buyer_config()


@pytest.fixture
def sent_case(store, config) -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": "PR-26-9001",
            "requisition_approval": "APPROVED",
            "delivery_site": "Monterrey / Plant 02",
            "items": [{"description": "Nitrile gloves", "quantity": 40, "unit": "BOX"}],
            "required_by": "2026-12-20",
        }
    )
    case = Case(
        case_id="PR-26-9001",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
    )
    start_rfq_drafting(case, store, config)
    ctx = ToolContext(store=store, config=config, today=date(2026, 12, 4))
    execute("search_suppliers", {"category": "safety_ppe"}, case, ctx)
    execute(
        "draft_rfq", {"supplier_ids": ["SUP-026", "SUP-029"], "message_body": "Hola"}, case, ctx
    )
    execute("submit_rfq_for_approval", {}, case, ctx)
    approve_and_send(case, "Alexis", store)
    case = store.load("PR-26-9001")
    case.reply_tokens = {TOKEN_026: "SUP-026", "zyxwvuts98": "SUP-029"}  # task 2 does this
    store.save(case)
    return case


def _supplier_inbox(config, supplier_id: str) -> str:
    from procurement_agent.mail.addresses import effective_supplier_email
    from procurement_agent.tools.suppliers import load_suppliers

    suppliers = load_suppliers()
    ids = [s.id for s in suppliers]
    supplier = next(s for s in suppliers if s.id == supplier_id)
    return effective_supplier_email(supplier, ids, config.email)


@pytest.fixture
def client(store, config, monkeypatch):
    monkeypatch.setenv("MAILGUN_WEBHOOK_SIGNING_KEY", KEY)
    llm = FakeLLM()
    app = create_app(store=store, config=config, llm_factory=lambda: llm)
    test_client = TestClient(app)
    test_client.llm = llm
    return test_client


_counter = iter(range(10_000))


def _form(
    recipient,
    sender="codeandalex@gmail.com",
    message_id=None,
    timestamp=None,
    token=None,
    signature=None,
    **extra,
):
    timestamp = timestamp or str(int(datetime.now(UTC).timestamp()))
    token = token or f"mg-token-{next(_counter)}"
    return {
        "recipient": recipient,
        "sender": sender,
        "from": f"Supplier Test <{sender}>",
        "subject": "RE: Request for Quotation RFQ-PR-26-9001",
        "body-plain": "Guantes $250 por caja, DAP Monterrey / Plant 02.",
        "stripped-text": "Guantes $250 por caja.",
        "Message-Id": message_id or f"<msg-{next(_counter)}@mail.gmail.com>",
        "In-Reply-To": "<rfq@quoly.app>",
        "timestamp": timestamp,
        "token": token,
        "signature": signature or _sign(timestamp, token),
        **extra,
    }


def _post(client, form):
    return client.post("/webhooks/mailgun/inbound", data=form)


def _inbox_files(store, mailbox="pa-alexis"):
    folder = store.root / "inbox" / mailbox
    return sorted(folder.glob("*.json")) if folder.exists() else []


# --- Signature -----------------------------------------------------------------------------------


def test_verify_signature_accepts_valid_and_rejects_replay(tmp_path):
    now = datetime.now(UTC)
    ts = str(int(now.timestamp()))
    seen = tmp_path / "seen.txt"
    verify_mailgun_signature(ts, "tok-1", _sign(ts, "tok-1"), KEY, now, seen)
    with pytest.raises(InvalidSignature, match="replay"):
        verify_mailgun_signature(ts, "tok-1", _sign(ts, "tok-1"), KEY, now, seen)


def test_verify_signature_rejects_wrong_and_old(tmp_path):
    now = datetime.now(UTC)
    ts = str(int(now.timestamp()))
    with pytest.raises(InvalidSignature):
        verify_mailgun_signature(ts, "tok-2", "0" * 64, KEY, now, tmp_path / "s.txt")
    old = str(int(now.timestamp()) - 3600)
    with pytest.raises(InvalidSignature, match="old|window"):
        verify_mailgun_signature(old, "tok-3", _sign(old, "tok-3"), KEY, now, tmp_path / "s.txt")


@pytest.mark.parametrize(
    "bad",
    [
        {"signature": "0" * 64},
        {"timestamp": str(int(datetime.now(UTC).timestamp()) - 3600)},
    ],
)
def test_bad_signature_is_403_and_nothing_happens(client, store, sent_case, bad):
    form = _form(f"pa-alexis+{TOKEN_026}@quoly.app")
    if "timestamp" in bad:
        form["timestamp"] = bad["timestamp"]
        form["signature"] = _sign(bad["timestamp"], form["token"])
    else:
        form.update(bad)
    response = _post(client, form)
    assert response.status_code == 403
    assert _inbox_files(store) == []
    assert store.load("PR-26-9001").quotes == []


def test_replayed_request_is_403(client, store, sent_case):
    form = _form("pa-alexis@quoly.app", sender="someone@else.example")  # stored, not processed
    assert _post(client, form).status_code == 200
    replay = dict(form, **{"Message-Id": "<another@mail.gmail.com>"})
    assert _post(client, replay).status_code == 403
    assert len(_inbox_files(store)) == 1


# --- Routing -------------------------------------------------------------------------------------


def test_quoly_messages_are_ignored_and_not_stored(client, store, sent_case):
    response = _post(client, _form("rfq-qa-123@quoly.app"))
    assert response.status_code == 200
    assert response.json()["status"] == "ignored_not_ours"
    assert not (store.root / "inbox").exists()


def test_plain_buyer_address_is_stored_in_inbox_only(client, store, sent_case):
    # From a sender who is not an allowed requester: stored, never processed (see Phase 7).
    response = _post(client, _form("pa-alexis@quoly.app", sender="someone@else.example"))
    assert response.status_code == 200
    assert len(_inbox_files(store)) == 1
    assert client.llm.calls == 0
    assert store.load("PR-26-9001").quotes == []


def test_reply_to_token_from_right_sender_becomes_a_quote(client, store, config, sent_case):
    inbox = _supplier_inbox(config, "SUP-026")  # e.g. codeandalex+supN@gmail.com
    base_sender = inbox.split("+")[0] + "@" + inbox.split("@")[1]  # Gmail replies from the base
    response = _post(client, _form(f"pa-alexis+{TOKEN_026}@quoly.app", sender=base_sender))
    assert response.status_code == 200
    case = store.load("PR-26-9001")
    assert [q.supplier_id for q in case.quotes] == ["SUP-026"]
    assert case.quotes[0].payload.recipient == f"pa-alexis+{TOKEN_026}@quoly.app"
    assert len(_inbox_files(store)) == 1


def test_right_token_wrong_sender_is_rejected(client, store, sent_case):
    _post(client, _form(f"pa-alexis+{TOKEN_026}@quoly.app", sender="intruder@evil.example"))
    assert store.load("PR-26-9001").quotes == []
    events = store.read_audit("unmatched")
    assert events[-1].event == "quote_rejected"
    assert "not the supplier" in events[-1].details["reason"]


def test_unknown_token_is_rejected(client, store, sent_case):
    _post(client, _form("pa-alexis+unknown999@quoly.app"))
    assert store.load("PR-26-9001").quotes == []
    assert "Unknown reply address" in store.read_audit("unmatched")[-1].details["reason"]


def test_duplicate_message_id_is_processed_once(client, store, config, sent_case):
    inbox = _supplier_inbox(config, "SUP-026")
    first = _form(f"pa-alexis+{TOKEN_026}@quoly.app", sender=inbox, message_id="<dup@x>")
    again = _form(f"pa-alexis+{TOKEN_026}@quoly.app", sender=inbox, message_id="<dup@x>")
    assert _post(client, first).status_code == 200
    response = _post(client, again)
    assert response.status_code == 200 and response.json()["status"] == "duplicate"
    assert len(store.load("PR-26-9001").quotes) == 1


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


# --- Attachments (Phase 8) ---------------------------------------------------------------------


def _supplier_reply_form(config):
    inbox = _supplier_inbox(config, "SUP-026")
    base_sender = inbox.split("+")[0] + "@" + inbox.split("@")[1]
    return _form(
        f"pa-alexis+{TOKEN_026}@quoly.app",
        sender=base_sender,
        **{"body-plain": "Please find our quote attached."},
    )


def test_quote_in_a_pdf_attachment_is_read(client, store, config, sent_case):
    from test_parse_inbound import _minimal_pdf

    pdf = _minimal_pdf("Nitrile gloves 245 MXN per box")
    response = client.post(
        "/webhooks/mailgun/inbound",
        data=_supplier_reply_form(config),
        files={"attachment-1": ("quote.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 200
    assert "Nitrile gloves 245 MXN per box" in client.llm.last_text  # sent to the extractor
    quote = store.load("PR-26-9001").quotes[0]
    assert quote.payload.attachments[0].name == "quote.pdf"
    saved = list((store.root / "inbox" / "pa-alexis" / "attachments").rglob("quote.pdf"))
    assert saved and saved[0].read_bytes() == pdf


def test_store_message_attachments_are_downloaded(client, store, config, sent_case, monkeypatch):
    import json

    import httpx
    from test_parse_inbound import _minimal_pdf

    from procurement_agent.mail.attachments import MailgunFetcher

    pdf = _minimal_pdf("Gloves 238 MXN")
    fetcher = MailgunFetcher(
        "key",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=pdf))
        ),
    )
    monkeypatch.setattr(MailgunFetcher, "from_env", classmethod(lambda cls: fetcher))
    listing = [
        {
            "url": "https://storage.mailgun.net/v3/x/attachments/0",
            "name": "quote.pdf",
            "content-type": "application/pdf",
            "size": len(pdf),
        }
    ]
    form = _supplier_reply_form(config) | {"attachments": json.dumps(listing)}
    assert _post(client, form).status_code == 200
    assert "Gloves 238 MXN" in client.llm.last_text


def test_messages_for_others_never_download_attachments(client, store, monkeypatch):
    import json

    from procurement_agent.mail.attachments import MailgunFetcher

    def boom(cls):
        raise AssertionError("must not download")

    monkeypatch.setattr(MailgunFetcher, "from_env", classmethod(boom))
    listing = [{"url": "https://x/0", "name": "a.pdf", "content-type": "application/pdf"}]
    form = _form("rfq-qa-1@quoly.app") | {"attachments": json.dumps(listing)}
    assert _post(client, form).json()["status"] == "ignored_not_ours"
