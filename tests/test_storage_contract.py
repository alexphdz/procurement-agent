"""Phase 18: the same behaviour on both storages — JSON files (tests, no DATABASE_URL) and
PostgreSQL. Postgres tests use the local test database and skip when it is not running; each
test uses its own organization, so they never see each other's data (nor the real data)."""

import threading
import time
import uuid
from datetime import UTC, datetime

import pytest

from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.rfq import AuditEvent, Case, CaseState
from procurement_agent.store import CaseNotFoundError, CaseStore

TEST_DB = "postgresql+psycopg://procure:procure-local@127.0.0.1:5433/procure_test"


def _postgres_available() -> bool:
    try:
        from sqlalchemy import text

        from procurement_agent.db.engine import get_engine

        with get_engine(TEST_DB).connect() as connection:
            connection.execute(text("select 1 from cases limit 1"))
        return True
    except Exception:
        return False


POSTGRES = _postgres_available()


@pytest.fixture(params=["files", "postgres"])
def store(request, tmp_path):
    if request.param == "files":
        return CaseStore(tmp_path)
    if not POSTGRES:
        pytest.skip("local test database not running (docker compose up -d db)")
    from procurement_agent.db.store import PgCaseStore

    return PgCaseStore(tmp_path, TEST_DB, organization=f"test-{uuid.uuid4().hex[:10]}")


def _case(case_id="PR-1", state=CaseState.INTAKE_DONE) -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": case_id,
            "requisition_approval": "APPROVED",
            "items": [{"description": "Gloves", "quantity": 40, "unit": "BOX"}],
        }
    )
    return Case(
        case_id=case_id,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
        state=state,
    )


# --- Cases and audit ---------------------------------------------------------------------------


def test_save_load_update_list_delete(store):
    store.save(_case("PR-1"))
    store.save(_case("PR-2"))
    case = store.load("PR-1")
    case.state = CaseState.RFQ_DRAFTING
    store.save(case)
    assert store.load("PR-1").state == CaseState.RFQ_DRAFTING
    assert [c.case_id for c in store.list_cases()] == ["PR-1", "PR-2"]
    assert store.exists("PR-2")
    store.delete("PR-2")
    assert not store.exists("PR-2")
    with pytest.raises(CaseNotFoundError):
        store.load("PR-2")


def test_audit_is_append_only_and_filtered_by_case(store):
    store.append_audit(AuditEvent(case_id="PR-1", actor="system", event="case_created"))
    store.append_audit(
        AuditEvent(case_id="PR-2", actor="Alexis", event="rfq_approved", details={"hash": "abc"})
    )
    assert [e.event for e in store.read_audit()] == ["case_created", "rfq_approved"]
    assert store.read_audit("PR-2")[0].details == {"hash": "abc"}


def test_lock_serializes_the_same_case_only(store):
    order = []

    def hold(case_id, label):
        with store.lock(case_id):
            order.append(f"{label}-in")
            time.sleep(0.15)
            order.append(f"{label}-out")

    threads = [threading.Thread(target=hold, args=("A", n)) for n in ("a1", "a2")]
    threads.append(threading.Thread(target=hold, args=("B", "b")))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    a = [e for e in order if e.startswith("a")]
    assert a in (["a1-in", "a1-out", "a2-in", "a2-out"], ["a2-in", "a2-out", "a1-in", "a1-out"])
    assert order.index("b-in") < max(order.index("a1-out"), order.index("a2-out"))


# --- Emails, requesters, chat, usage -------------------------------------------------------------


def test_every_email_is_recorded_with_its_status(store):
    at = datetime(2026, 12, 5, tzinfo=UTC)
    store.log_email(
        "in",
        "<m1@gmail.com>",
        at=at,
        from_address="sup@x.example",
        to_addresses=["pa-alexis+tok@quoly.app"],
        subject="RE: RFQ",
        body="250 MXN",
        kind="inbound",
    )
    store.log_email(
        "in",
        "<m1@gmail.com>",
        at=at,
        from_address="sup@x.example",
        to_addresses=[],
        subject="dup",
        body="",
    )  # same message again: ignored
    store.update_email(
        "in", "<m1@gmail.com>", status="quote", kind="quote", case_id="PR-1", detail="Q-1 (VALID)"
    )
    store.log_email(
        "out",
        "<rfq-1@quoly.app>",
        at=at,
        from_address="pa-alexis@quoly.app",
        to_addresses=["sup@x.example"],
        subject="RFQ",
        body="Hola",
        kind="rfq",
        case_id="PR-1",
        supplier_id="SUP-1",
        status="sent",
    )
    emails = store.read_emails(case_id="PR-1")
    assert [(e["direction"], e["kind"], e["status"]) for e in emails] == [
        ("in", "quote", "quote"),
        ("out", "rfq", "sent"),
    ]
    assert emails[0]["subject"] == "RE: RFQ" and emails[0]["detail"] == "Q-1 (VALID)"


def test_requester_directory(store):
    assert store.requester_email("maintenance") is None
    store.save_requester_email("maintenance", "a@b.example")
    store.save_requester_email("maintenance", "c@d.example")
    assert store.requester_email("maintenance") == "c@d.example"


def test_chat_history_and_cards(store):
    from procurement_agent.models.chat import Proposal, ProposalStatus

    chat = store.chat()
    chat.add("buyer", "hola", focus="PR-1")
    card = Proposal(id="p1", case_id="PR-1", action="rfq_changes", summary="Redo")
    chat.add("agent", proposal=card)
    chat.set_status("p1", ProposalStatus.CONFIRMED)
    chat.set_decided("p1", {"supplier_id": "SUP-1"})
    messages = chat.messages()
    assert [m.role for m in messages] == ["buyer", "agent"]
    assert chat.proposal("p1").status == ProposalStatus.CONFIRMED
    assert chat.proposal("p1").decided == {"supplier_id": "SUP-1"}
    chat.set_thinking(True)
    assert chat.thinking()
    chat.set_thinking(False)
    assert not chat.thinking()


def test_usage_log_with_case_links(store):
    from procurement_agent.llm.usage import link_scope_to_case, summarize, usage_scope

    log = store.usage_log()
    with usage_scope(purpose="request_extraction") as scope:
        log.append(
            {
                "type": "call",
                "at": "2026-12-05T10:00:00+00:00",
                "model": "m",
                "purpose": "request_extraction",
                "case_id": None,
                "scope": scope.id,
                "run": None,
                "input_tokens": 10,
                "output_tokens": 5,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "cost_usd": 0.001,
                "cost_estimated": False,
                "latency_ms": 12.0,
                "request_id": "r1",
            }
        )
    link_scope_to_case(log, scope, "PR-9")
    assert summarize(log.read(), case_id="PR-9")["calls"] == 1


# --- The whole flow on Postgres ----------------------------------------------------------------


@pytest.mark.skipif(not POSTGRES, reason="local test database not running")
def test_pipeline_runs_on_postgres(tmp_path):
    from datetime import date

    from test_pipeline import AGENT_TURNS, FakeLLM, _extracted

    from procurement_agent.config import load_buyer_config
    from procurement_agent.db.store import PgCaseStore
    from procurement_agent.workflow.pipeline import approve_and_send, run_pipeline

    store = PgCaseStore(tmp_path, TEST_DB, organization=f"test-{uuid.uuid4().hex[:10]}")
    path = tmp_path / "request.txt"
    path.write_text("Need 40 boxes of gloves", encoding="utf-8")
    case = run_pipeline(
        path,
        FakeLLM(_extracted(), list(AGENT_TURNS)),
        store,
        load_buyer_config(),
        date(2026, 12, 4),
    ).case
    assert case.state == CaseState.RFQ_PENDING_APPROVAL
    approve_and_send(store.load(case.case_id), "Alexis", store)
    assert store.load(case.case_id).state == CaseState.RFQ_SENT
    assert {e["kind"] for e in store.read_emails(case_id=case.case_id)} == {"rfq"}
    assert "rfq_sent" in [e.event for e in store.read_audit(case.case_id)]


@pytest.mark.skipif(not POSTGRES, reason="local test database not running")
def test_import_runtime_moves_everything_once(tmp_path):
    from datetime import date

    from test_pipeline import AGENT_TURNS, FakeLLM, _extracted

    from procurement_agent.config import load_buyer_config
    from procurement_agent.db.importer import import_runtime
    from procurement_agent.db.store import PgCaseStore
    from procurement_agent.workflow.pipeline import approve_and_send, run_pipeline

    files = CaseStore(tmp_path / "runtime")  # today's data, in files
    path = tmp_path / "request.txt"
    path.write_text("Need 40 boxes of gloves", encoding="utf-8")
    case = run_pipeline(
        path,
        FakeLLM(_extracted(), list(AGENT_TURNS)),
        files,
        load_buyer_config(),
        date(2026, 12, 4),
    ).case
    approve_and_send(files.load(case.case_id), "Alexis", files)
    files.chat().add("buyer", "hola")
    files.save_requester_email("warehouse", "a@b.example")
    files.usage_log().append(
        {
            "type": "call",
            "at": "2026-12-05T10:00:00+00:00",
            "model": "m",
            "purpose": "chat",
            "case_id": None,
            "scope": None,
            "run": None,
            "input_tokens": 1,
            "output_tokens": 1,
            "cost_usd": 0.0,
        }
    )

    pg = PgCaseStore(tmp_path / "files", TEST_DB, organization=f"test-{uuid.uuid4().hex[:10]}")
    first = import_runtime(files.root, pg)
    second = import_runtime(files.root, pg)  # idempotent
    assert first["cases"] == 1 and second["cases"] == 1
    assert pg.load(case.case_id).state == CaseState.RFQ_SENT
    assert len(pg.read_audit()) == len(files.read_audit())
    assert [m.text for m in pg.chat().messages()] == ["hola"]
    assert pg.requester_email("warehouse") == "a@b.example"
    assert len(pg.usage_log().read()) == 1
    assert {e["kind"] for e in pg.read_emails(case_id=case.case_id)} == {"rfq"}
    assert len(pg.read_emails()) == 2  # two RFQ emails, not duplicated by the second import


def test_supplier_directory(store):
    from procurement_agent.tools.suppliers import load_suppliers

    seed = load_suppliers()[0]
    store.save_supplier(seed, source="seed")
    store.save_supplier(seed.model_copy(update={"lead_time_days": 99}), source="manual")
    saved = {s.id: s for s in store.list_suppliers()}
    assert saved[seed.id].lead_time_days == 99


def test_price_memory(store):
    from datetime import date

    from procurement_agent.memory.embeddings import FakeEmbedder
    from procurement_agent.models.memory import PriceRecord

    record = PriceRecord(
        source="import",
        source_ref="PO-1:1",
        description="Nitrile gloves",
        specifications="",
        quantity=10,
        unit="BOX",
        unit_price=250.0,
        currency="MXN",
        supplier_name="X",
        at=date(2026, 5, 1),
    )
    vector = FakeEmbedder().embed(["Nitrile gloves"])[0]
    assert store.add_prices([(record, vector)], "fake") == 1
    assert store.add_prices([(record, vector)], "fake") == 0  # same source_ref
    [(found, similarity)] = store.search_prices(vector, limit=5)
    assert found.unit_price == 250.0 and similarity == pytest.approx(1.0)
