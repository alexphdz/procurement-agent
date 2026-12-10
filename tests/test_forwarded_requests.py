"""V1-02: a forwarded purchase request belongs to the original sender, not to the forwarder."""

from test_email_intake import NOW, FakeLLM, _config, _form, store  # noqa: F401

from procurement_agent.llm.client import load_prompt
from procurement_agent.mail.inbound import document_from_payload, handle_inbound
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.workflow.questions import requester_email

FORWARDED = """Te reenvío la solicitud del almacén.

---------- Forwarded message ---------
From: Ana López <ana.lopez@almacen-demo.example>
Date: Wed, Dec 9, 2026 at 9:10 AM
Subject: Solicitud PR-26-9101 guantes
To: Alexis <codeandalex@gmail.com>

Necesitamos 40 cajas de guantes de nitrilo talla M para Monterrey / Plant 02 antes del
2026-12-20. Aprobado. Centro de costo ALM-200.
Ana López — Almacén
"""


def _forwarded_form(sender="codeandalex@gmail.com"):
    return _form(
        sender=sender, subject="Fwd: Solicitud PR-26-9101 guantes", **{"body-plain": FORWARDED}
    )


def test_the_original_sender_is_the_requester(store):  # noqa: F811
    llm = FakeLLM()
    result = handle_inbound(_forwarded_form(), store, _config(), llm, NOW)
    assert result.status == "request"
    case = store.load("PR-26-9101")
    assert case.inbound.metadata["from"] == "ana.lopez@almacen-demo.example"
    assert case.inbound.metadata["forwarded_by"] == "codeandalex@gmail.com"
    assert requester_email(case, store) == "ana.lopez@almacen-demo.example"  # questions go there
    assert "From: ana.lopez@almacen-demo.example" in llm.last_text
    assert "Forwarded By: codeandalex@gmail.com" in llm.last_text


def test_a_plain_email_keeps_its_sender(store):  # noqa: F811
    payload = WebhookPayload(
        from_email="codeandalex@gmail.com", to="pa-alexis@quoly.app", subject="Solicitud",
        body="Necesitamos 40 cajas de guantes.", received_at=NOW,
    )  # fmt: skip
    document = document_from_payload(payload)
    assert document.metadata["from"] == "codeandalex@gmail.com"
    assert "forwarded_by" not in document.metadata


def test_a_forward_from_a_sender_who_is_not_allowed_is_not_processed(store):  # noqa: F811
    llm = FakeLLM()
    result = handle_inbound(
        _forwarded_form(sender="someone@else.example"), store, _config(), llm, NOW
    )
    assert result.status == "ignored_sender" and llm.extract_calls == 0


def test_the_extraction_prompt_explains_forwarded_messages():
    prompt = load_prompt("extract_purchase_request")
    assert "forwarded" in prompt.lower() and "original sender" in prompt.lower()
