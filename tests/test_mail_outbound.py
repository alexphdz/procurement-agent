"""Phase 6 outbound email: senders, allowlist, test inboxes, reply tokens, RFQ/PO delivery.
No test touches the network: Mailgun is replaced by an httpx.MockTransport."""

import base64
from datetime import UTC, date, datetime
from urllib.parse import parse_qs

import httpx
import pytest

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.mail.addresses import parse_recipient
from procurement_agent.mail.senders import (
    EmailBlocked,
    EmailSendError,
    MailgunSender,
    OutgoingEmail,
    deliver,
)
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest, SupplierCategory
from procurement_agent.models.purchase_order import PoLine, PurchaseOrder
from procurement_agent.models.rfq import ApprovalDecision, ApprovalRecord, Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.purchase_order import send_purchase_order
from procurement_agent.tools.rfq import (
    RfqError,
    draft_rfq,
    search_suppliers_for_case,
    send_rfq,
    start_rfq_drafting,
    submit_rfq_for_approval,
)
from procurement_agent.workflow.approvals import approve_rfq

TODAY = date(2026, 12, 4)
TEST_INBOXES = {
    "codeandalex+sup1@gmail.com",
    "codeandalex+sup2@gmail.com",
    "codeandalex+sup3@gmail.com",
}


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


def _config(mode: str = "simulated", **email) -> BuyerConfig:
    data = load_buyer_config().model_dump(mode="json")
    data["email"] |= {"mode": mode, **email}
    return BuyerConfig.model_validate(data)


class FakeMailgun:
    """Records every request; answers with the given status."""

    def __init__(self, status: int = 200):
        self.status = status
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status >= 300:
            return httpx.Response(self.status, text="mailgun is down")
        n = len(self.requests)
        return httpx.Response(200, json={"id": f"<msg-{n}@quoly.app>", "message": "Queued."})

    def sender(self) -> MailgunSender:
        client = httpx.Client(transport=httpx.MockTransport(self.handler))
        return MailgunSender("key-123", "quoly.app", "https://api.mailgun.net", client=client)

    def _multipart(self, index: int):
        from email.parser import BytesParser
        from email.policy import default

        request = self.requests[index]
        header = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
        return BytesParser(policy=default).parsebytes(header + request.content)

    def form(self, index: int = 0) -> dict[str, list[str]]:
        request = self.requests[index]
        if not request.headers["content-type"].startswith("multipart/"):
            return parse_qs(request.content.decode())
        fields: dict[str, list[str]] = {}
        for part in self._multipart(index).iter_parts():
            if part.get_filename() is None:
                name = part.get_param("name", header="content-disposition")
                value = part.get_payload(decode=True).decode("utf-8")  # httpx sends UTF-8
                fields.setdefault(name, []).append(value)
        return fields

    def files(self, index: int = 0) -> list[tuple[str, bytes]]:
        request = self.requests[index]
        if not request.headers["content-type"].startswith("multipart/"):
            return []
        return [
            (part.get_filename(), part.get_payload(decode=True))
            for part in self._multipart(index).iter_parts()
            if part.get_filename() is not None
        ]


def _approved_case(store, config) -> Case:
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
    search_suppliers_for_case(case, SupplierCategory.SAFETY_PPE, store, config, today=TODAY)
    draft_rfq(case, ["SUP-026", "SUP-029"], "Please quote.", store, config, today=TODAY)
    submit_rfq_for_approval(case, store)
    approve_rfq(case, "Alexis", store)
    return case


def _email(**overrides) -> OutgoingEmail:
    data = {
        "from_address": "pa-alexis@quoly.app",
        "from_name": "Alexis — Demo Manufacturing",
        "to": ["codeandalex+sup1@gmail.com"],
        "reply_to": "pa-alexis+abc234defg@quoly.app",
        "subject": "Request for Quotation RFQ-PR-26-9001",
        "text": "Please quote.",
        "kind": "rfq",
        "case_id": "PR-26-9001",
        "supplier_id": "SUP-026",
    }
    return OutgoingEmail.model_validate({**data, **overrides})


# --- deliver -----------------------------------------------------------------------------------


def test_simulated_mode_records_and_sends_nothing(store):
    mailgun = FakeMailgun()
    result = deliver(_email(), _config().email, store, sender=mailgun.sender())
    assert result.sent is False and result.message_id is None
    assert mailgun.requests == []
    text = result.recorded_path.read_text(encoding="utf-8")
    assert result.recorded_path == store.outbox_dir / "RFQ-PR-26-9001" / "SUP-026.txt"
    assert "From: Alexis — Demo Manufacturing <pa-alexis@quoly.app>" in text
    assert "Reply-To: pa-alexis+abc234defg@quoly.app" in text
    assert "Please quote." in text


def test_mailgun_mode_posts_the_right_fields(store):
    mailgun = FakeMailgun()
    result = deliver(_email(), _config("mailgun").email, store, sender=mailgun.sender())
    assert result.sent is True and result.message_id == "<msg-1@quoly.app>"
    request = mailgun.requests[0]
    assert str(request.url) == "https://api.mailgun.net/v3/quoly.app/messages"
    assert request.headers["authorization"] == "Basic " + base64.b64encode(b"api:key-123").decode()
    form = mailgun.form()
    assert form["from"] == ["Alexis — Demo Manufacturing <pa-alexis@quoly.app>"]
    assert form["to"] == ["codeandalex+sup1@gmail.com"]
    assert form["subject"] == ["Request for Quotation RFQ-PR-26-9001"]
    assert form["h:Reply-To"] == ["pa-alexis+abc234defg@quoly.app"]
    assert form["text"] == ["Please quote."]
    assert result.recorded_path.exists()


def test_recipient_not_allowed_is_blocked(store):
    mailgun = FakeMailgun()
    with pytest.raises(EmailBlocked, match="real-supplier@example.com"):
        deliver(
            _email(to=["Real-Supplier@example.com"]),
            _config("mailgun").email,
            store,
            sender=mailgun.sender(),
        )
    assert mailgun.requests == []
    assert not store.outbox_dir.exists()  # nothing sent, nothing recorded as sent


def test_allowlist_is_exact_including_plus_tag(store):
    mailgun = FakeMailgun()
    with pytest.raises(EmailBlocked):
        deliver(
            _email(to=["codeandalex@gmail.com"]),
            _config("mailgun").email,
            store,
            sender=mailgun.sender(),
        )
    deliver(
        _email(to=["CodeAndAlex+SUP1@gmail.com"]),
        _config("mailgun").email,
        store,
        sender=mailgun.sender(),
    )
    assert len(mailgun.requests) == 1


def test_mailgun_error_raises_and_records_nothing(store):
    mailgun = FakeMailgun(status=500)
    with pytest.raises(EmailSendError, match="mailgun is down"):
        deliver(_email(), _config("mailgun").email, store, sender=mailgun.sender())
    assert not store.outbox_dir.exists()


def test_mailgun_sender_from_env_requires_the_keys(monkeypatch):
    for name in ("MAILGUN_API_KEY", "MAILGUN_DOMAIN", "MAILGUN_API_BASE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("procurement_agent.mail.senders.load_dotenv", lambda: None)
    with pytest.raises(RuntimeError, match="MAILGUN_API_KEY"):
        MailgunSender.from_env()


# --- send_rfq ----------------------------------------------------------------------------------


def test_rfq_goes_to_test_inboxes_with_one_reply_token_per_supplier(store):
    config = _config("mailgun")
    case = _approved_case(store, config)
    mailgun = FakeMailgun()
    send_rfq(case, store, config=config, sender=mailgun.sender())

    assert case.state == CaseState.RFQ_SENT
    assert len(mailgun.requests) == 2
    recipients = [mailgun.form(i)["to"][0] for i in range(2)]
    assert set(recipients) <= TEST_INBOXES  # fictitious supplier emails replaced
    assert sorted(case.reply_tokens.values()) == ["SUP-026", "SUP-029"]
    assert len(set(case.reply_tokens)) == 2
    for i in range(2):
        reply_to = mailgun.form(i)["h:Reply-To"][0]
        mailbox, token = parse_recipient(reply_to, config.email)
        assert mailbox == "pa-alexis" and token in case.reply_tokens
        assert mailgun.form(i)["from"] == ["Alexis — Demo Manufacturing <pa-alexis@quoly.app>"]
    events = store.read_audit(case.case_id)
    assert events[-1].event == "rfq_sent"
    assert events[-1].details["message_ids"] == ["<msg-1@quoly.app>", "<msg-2@quoly.app>"]


def test_rfq_outbox_shows_the_effective_address(store):
    config = _config()
    case = _approved_case(store, config)
    send_rfq(case, store, config=config)
    text = (store.outbox_dir / "RFQ-PR-26-9001" / "SUP-026.txt").read_text(encoding="utf-8")
    to_line = next(line for line in text.splitlines() if line.startswith("To: "))
    assert to_line.removeprefix("To: ") in TEST_INBOXES
    assert "40 BOX" in text and "DAP Monterrey / Plant 02" in text


def test_blocked_rfq_sends_nothing_and_stays_approved(store):
    config = _config("mailgun")
    config.email.allowed_recipients.clear()  # the test inboxes are no longer allowed
    case = _approved_case(store, config)
    mailgun = FakeMailgun()
    with pytest.raises(RfqError, match="blocked"):
        send_rfq(case, store, config=config, sender=mailgun.sender())
    assert mailgun.requests == []
    assert case.state == CaseState.RFQ_APPROVED
    assert store.load(case.case_id).state == CaseState.RFQ_APPROVED
    assert store.read_audit(case.case_id)[-1].event == "email_blocked"


def test_mailgun_failure_keeps_the_rfq_approved(store):
    config = _config("mailgun")
    case = _approved_case(store, config)
    with pytest.raises(RfqError, match="mailgun is down"):
        send_rfq(case, store, config=config, sender=FakeMailgun(status=500).sender())
    assert store.load(case.case_id).state == CaseState.RFQ_APPROVED
    assert store.read_audit(case.case_id)[-1].event == "email_failed"


def test_default_call_still_works_in_simulated_mode(store):
    case = _approved_case(store, load_buyer_config())
    paths = send_rfq(case, store)
    assert case.state == CaseState.RFQ_SENT and len(paths) == 2


# --- send_purchase_order -----------------------------------------------------------------------


def _po_case(store) -> Case:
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
    po = PurchaseOrder(
        po_number="PO-PR-26-9001",
        case_id="PR-26-9001",
        supplier_id="SUP-029",
        supplier_name="Protección Industrial Regiomontana",
        supplier_email="ventas@proteccion-regio.example",
        quote_id="Q-RFQ-PR-26-9001-SUP-029-1",
        lines=[
            PoLine(
                rfq_item=1,
                description="Nitrile gloves",
                quantity=40,
                unit="BOX",
                unit_price=240.0,
                line_total=9600.0,
            )
        ],
        subtotal=9600.0,
        total=9600.0,
        currency="MXN",
        delivery_site="Monterrey / Plant 02",
        message_body="Estimados, adjuntamos la orden de compra.",
        author="system",
    )
    case = Case(
        case_id="PR-26-9001",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
        state=CaseState.PO_APPROVED,
        po_versions=[po],
        po_approval=ApprovalRecord(
            decision=ApprovalDecision.APPROVED,
            decided_by="Alexis",
            decided_at=datetime(2026, 12, 7, tzinfo=UTC),
            content_hash=po.content_hash(),
        ),
    )
    store.save(case)
    return case


def test_po_is_sent_from_the_buyer_to_the_test_inbox(store):
    config = _config("mailgun")
    case = _po_case(store)
    mailgun = FakeMailgun()
    send_purchase_order(case, store, config, sender=mailgun.sender())
    form = mailgun.form()
    assert case.state == CaseState.PO_SENT
    assert form["to"][0] in TEST_INBOXES
    assert form["from"] == ["Alexis — Demo Manufacturing <pa-alexis@quoly.app>"]
    assert form["h:Reply-To"] == ["pa-alexis@quoly.app"]
    assert form["subject"] == ["Purchase Order PO-PR-26-9001"]
    assert "9,600.00" in form["text"][0]


def test_blocked_po_is_not_sent(store):
    config = _config("mailgun")
    config.email.allowed_recipients.clear()
    case = _po_case(store)
    mailgun = FakeMailgun()
    with pytest.raises(RfqError, match="blocked"):
        send_purchase_order(case, store, config, sender=mailgun.sender())
    assert mailgun.requests == [] and case.state == CaseState.PO_APPROVED


def test_po_documents_are_attached_to_the_email(store):
    config = _config("mailgun")
    case = _po_case(store)
    mailgun = FakeMailgun()
    documents = send_purchase_order(case, store, config, sender=mailgun.sender())
    files = mailgun.files()
    assert [name for name, _ in files] == [p.name for p in documents] == ["PO-PR-26-9001.pdf"]
    assert files[0][1].startswith(b"%PDF")
    assert mailgun.form()["subject"] == ["Purchase Order PO-PR-26-9001"]  # fields still sent


def test_every_configured_po_format_is_attached(store):
    config = _config("mailgun")
    config.purchase_order_formats[:] = ["PDF", "XLSX"]
    mailgun = FakeMailgun()
    send_purchase_order(_po_case(store), store, config, sender=mailgun.sender())
    assert sorted(name for name, _ in mailgun.files()) == [
        "PO-PR-26-9001.pdf",
        "PO-PR-26-9001.xlsx",
    ]


def test_simulated_record_lists_the_attachments(store):
    config = _config("simulated")
    send_purchase_order(_po_case(store), store, config)
    record = (store.outbox_dir / "PO-PR-26-9001" / "SUP-029.txt").read_text()
    assert "Attachments: PO-PR-26-9001.pdf" in record
