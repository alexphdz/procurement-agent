"""Phase 13: buyer UI backend (board, case view, new request, human gates, live work)."""

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from test_comparison_workflow import SUP_026, SUP_029, _receive, sent_case  # noqa: F401
from test_pipeline import AGENT_TURNS, FakeLLM, _extracted

from procurement_agent.config import load_buyer_config
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.server import create_app
from procurement_agent.store import CaseStore
from procurement_agent.web import views
from procurement_agent.workflow.jobs import Job, JobTracker, busy_cases

TODAY = date(2026, 12, 4)


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


def _client(store, llm=None):
    app = create_app(
        store=store,
        config=load_buyer_config(),
        llm_factory=lambda: llm or FakeLLM(_extracted(), list(AGENT_TURNS)),
    )
    return TestClient(app)


# --- Board and new request -------------------------------------------------------------------


def test_empty_board_has_the_columns_and_the_page_is_served(store):
    client = _client(store)
    board = client.get("/api/board").json()
    assert [c["key"] for c in board["columns"]] == [
        "request",
        "rfq",
        "quotes",
        "comparison",
        "po",
        "done",
    ]
    assert board["cards"] == [] and board["mode"] == "simulated"
    old = client.get("/app", follow_redirects=False)
    assert old.status_code == 307 and old.headers["location"] == "/ui/"


def test_the_private_app_stays_out_of_search_results(store):
    client = _client(store)
    for path in ("/", "/api/board", "/api/auth/me"):
        response = client.get(path, follow_redirects=False)
        assert response.headers["x-robots-tag"] == "noindex, nofollow", path
    robots = client.get("/robots.txt")
    assert robots.status_code == 200 and "Disallow: /api/" in robots.text


def test_pasted_request_becomes_a_case_waiting_for_approval(store):
    client = _client(store)
    assert client.post("/api/requests", data={"text": "Need 40 boxes of gloves"}).status_code == 200
    board = client.get("/api/board").json()  # background work already ran (TestClient)
    card = board["cards"][0]
    assert (card["case_id"], card["column"], card["action"]) == ("PR-26-9001", "rfq", "approve_rfq")
    assert board["needs_you"][0]["case_id"] == "PR-26-9001"
    assert board["incoming"] == [] and not card["busy"]  # the job is over
    assert board["activity"][-1]["text"] == "New request"


def test_uploaded_file_is_read_and_unsupported_types_refused(store):
    client = _client(store)
    files = {"file": ("request.txt", b"Need 40 boxes of gloves", "text/plain")}
    assert client.post("/api/requests", files=files).status_code == 200
    assert store.exists("PR-26-9001")
    bad = {"file": ("virus.exe", b"MZ", "application/octet-stream")}
    assert client.post("/api/requests", files=bad).status_code == 400
    assert client.post("/api/requests", data={"text": "  "}).status_code == 400


def test_a_failed_job_shows_up_in_the_activity_feed(store):
    class Broken(FakeLLM):
        def extract(self, *args):
            raise RuntimeError("model unavailable")

    client = _client(store, Broken(None))
    client.post("/api/requests", data={"text": "Need gloves"})
    activity = client.get("/api/board").json()["activity"]
    assert activity[0]["text"] == "Background work failed" and activity[0]["problem"]
    assert "model unavailable" in activity[0]["detail"]


# --- Human gates -------------------------------------------------------------------------------


def _pending(store):
    _client(store).post("/api/requests", data={"text": "Need 40 boxes of gloves"})
    return store.load("PR-26-9001")


def test_approving_the_rfq_sends_it_and_suppliers_reply_in_demo_mode(store, monkeypatch):
    replied = []
    monkeypatch.setattr(
        "procurement_agent.simulation.suppliers.simulate_replies",
        lambda case_id, *a, **k: replied.append(case_id),
    )
    _pending(store)
    client = _client(store)
    assert client.post("/api/cases/PR-26-9001/approve-rfq").status_code == 200
    case = store.load("PR-26-9001")
    assert case.state == CaseState.RFQ_SENT and case.approval.decided_by == "Alexis"
    assert replied == ["PR-26-9001"]
    again = client.post("/api/cases/PR-26-9001/approve-rfq")
    assert again.status_code == 409 and "RFQ_PENDING_APPROVAL" in again.json()["detail"]


def test_rejecting_the_rfq_records_the_reason(store):
    _pending(store)
    response = _client(store).post(
        "/api/cases/PR-26-9001/reject-rfq", json={"reason": "Wrong suppliers"}
    )
    assert response.status_code == 200
    case = store.load("PR-26-9001")
    assert case.state == CaseState.RFQ_REJECTED and case.approval.comment == "Wrong suppliers"


def test_choosing_rank_two_without_a_reason_is_refused(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")  # rank 1
    client = _client(store)
    refused = client.post("/api/cases/PR-26-9001/choose", json={"supplier_id": "SUP-026"})
    assert refused.status_code == 409 and "reason is required" in refused.json()["detail"]


def test_unknown_case_is_404_and_files_cannot_escape_the_case_folder(store):
    client = _client(store)
    assert client.get("/api/cases/PR-NOPE").status_code == 404
    (store.root / "secret.txt").write_text("x")
    assert client.get("/api/cases/PR-1/files/..%2Fsecret.txt").status_code == 404


def test_case_view_has_steps_timeline_and_files(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    detail = _client(store).get("/api/cases/PR-26-9001").json()
    assert detail["card"]["action"] == "choose_supplier"
    assert [s["status"] for s in detail["steps"]][:7] == ["done"] * 6 + ["current"]
    assert any(e["text"] == "Comparison ready" for e in detail["timeline"])
    assert detail["files"] and detail["files"][0].endswith(".xlsx")
    assert (
        _client(store).get(f"/api/cases/PR-26-9001/files/{detail['files'][0]}").status_code == 200
    )


# --- Live work ---------------------------------------------------------------------------------


def test_case_lock_marks_the_case_busy_while_held(store):
    with store.lock("PR-1"):
        assert busy_cases(store) == {"PR-1"}
    assert busy_cases(store) == set()


def test_jobs_are_shown_while_running_and_attach_to_their_case(store):
    tracker = JobTracker(store)
    with tracker.track("Reading request.txt") as job:
        assert [j.label for j in tracker.active()] == ["Reading request.txt"]
        tracker.update(job, label="Agent: searching suppliers", case_id="PR-1")
        assert tracker.active()[0].case_id == "PR-1"
    assert tracker.active() == []


def test_stale_jobs_from_a_crashed_server_are_ignored(store):
    tracker = JobTracker(store)
    tracker.write(Job(label="old", started_at="2026-01-01T00:00:00+00:00"))
    assert tracker.active() == []


# --- Views -------------------------------------------------------------------------------------


def _case(action=NextAction.RFQ, state=CaseState.INTAKE_DONE) -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": "PR-1",
            "requisition_approval": "APPROVED",
            "items": [{"description": "Gloves", "quantity": 1, "unit": "BOX"}],
        }
    )
    return Case(
        case_id="PR-1",
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=action),
        state=state,
    )


@pytest.mark.parametrize(
    ("action", "column", "attention"),
    [
        (NextAction.DO_NOT_SOURCE, "done", False),
        (NextAction.CLARIFY, "request", True),
        (NextAction.HOLD_FOR_APPROVAL, "request", True),
    ],
)
def test_requests_that_stop_after_intake(action, column, attention):
    card = views.card(_case(action), TODAY)
    assert (card["column"], card["attention"], card["action"]) == (column, attention, None)
    assert views.steps(_case(action))[0]["status"] == "stopped"


def test_an_agent_that_stopped_is_flagged_but_a_working_one_is_not():
    stuck = _case(state=CaseState.RFQ_DRAFTING)
    assert views.card(stuck, TODAY)["attention"]
    working = views.card(stuck, TODAY, busy_label="Agent: drafting the RFQ")
    assert working["busy"] and not working["attention"]
    assert views.steps(stuck, busy=True)[1]["status"] == "working"


def test_deadline_words():
    assert views.deadline_text(date(2026, 12, 9), TODAY) == "closes in 5 days"
    assert views.deadline_text(TODAY, TODAY) == "closes today"
    assert views.deadline_text(date(2026, 12, 1), TODAY) == "deadline passed"


def test_the_official_ui_is_served_at_ui_once_built(tmp_path):
    """UI-01: frontend/dist (React) at /ui next to the current /app; nothing without a build."""
    from fastapi import FastAPI

    from procurement_agent.web.api import mount_official_ui

    missing = FastAPI()
    mount_official_ui(missing, tmp_path / "no-build")
    answer = TestClient(missing).get("/ui/")
    assert answer.status_code == 503 and "npm --prefix frontend run build" in answer.text

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>QUOMP</title>", encoding="utf-8")
    (dist / "assets" / "app.css").write_text("body{}", encoding="utf-8")
    built = FastAPI()
    mount_official_ui(built, dist)
    client = TestClient(built)
    assert "QUOMP" in client.get("/ui/").text
    assert client.get("/ui/assets/app.css").status_code == 200


# --- UI-02: what the official UI's Cases home needs ---------------------------------------------


def test_cards_carry_the_figures_of_their_decision(store):
    """A pending RFQ says how many suppliers and the answer-by date; a ready comparison the best."""
    _pending(store)
    card = _client(store).get("/api/board").json()["cards"][0]
    assert card["title_main"] and card["more_items"] >= 0
    assert card["figures"]["suppliers"] == len(store.load("PR-26-9001").current_rfq.supplier_ids)
    assert card["figures"]["answer_by"] == card["deadline"]
    assert card["updated_at"] >= card["created_at"]


def test_a_comparison_card_names_the_best_offer(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")  # everyone replied: the comparison is ready
    card = next(
        c for c in _client(store).get("/api/board").json()["cards"] if c["case_id"] == "PR-26-9001"
    )
    assert card["action"] == "choose_supplier"
    figures = card["figures"]
    assert figures["best_supplier"] and figures["best_total"] > 0 and figures["currency"]


def test_activity_says_who_acted_and_marks_decisions(store):
    from procurement_agent.models.rfq import AuditEvent

    at = datetime(2026, 12, 4, 10, tzinfo=UTC)
    who = {
        "rfq_approved": ("Alexis", "member", True),
        "rfq_drafted": ("agent", "agent", False),
        "quote_received": ("system", "supplier", False),
        "questions_answered": ("ana@plant.mx", "requester", False),
        "email_failed": ("system", "agent", False),
    }
    for event, (actor, kind, decision) in who.items():
        line = views.describe(AuditEvent(case_id="PR-26-9001", actor=actor, event=event, at=at))
        assert (line["who"], line["decision"]) == (kind, decision), event


def test_sign_in_links_land_in_the_buyer_ui(tmp_path, monkeypatch):
    from test_login_web import _client as auth_client

    from procurement_agent import auth
    from procurement_agent.accounts import FileAccounts

    monkeypatch.setenv("PROCURE_RUNTIME_DIR", str(tmp_path))
    accounts = FileAccounts(tmp_path)
    auth.create_organization(
        accounts, "default", "Demo", "pa-alexis", "alexphyt@gmail.com", "Alexis"
    )
    client = auth_client(tmp_path)
    client.post("/api/auth/request-link", json={"email": "alexphyt@gmail.com"})
    mail = sorted((tmp_path / "accounts" / "outbox").glob("*.txt"))[-1].read_text()
    link = next(line for line in mail.splitlines() if "/auth/verify?token=" in line)
    landed = client.get(link.split("8000", 1)[1], follow_redirects=False)
    assert landed.headers["location"] == "/ui/#/"
    expired = client.get("/auth/verify?token=forged", follow_redirects=False)
    assert expired.headers["location"] == "/ui/#/login?expired=1"


# --- UI-03: what the official UI's case screen needs -------------------------------------------


def test_the_case_view_shows_the_exact_outgoing_email_and_the_suppliers(store):
    """The buyer approves what is really sent: subject per supplier and the full rendered body."""
    from procurement_agent.tools.rfq import render_rfq_body

    case = _pending(store)
    detail = _client(store).get("/api/cases/PR-26-9001").json()
    rfq = case.current_rfq
    outgoing = detail["outgoing"]["rfq"]
    assert outgoing["body"] == render_rfq_body(rfq)
    assert set(outgoing["subjects"]) == set(rfq.supplier_ids)
    first = rfq.supplier_ids[0]
    info = detail["supplier_info"][first]
    assert info["name"] in outgoing["subjects"][first] and "@" in info["email"]
    assert detail["min_quotes"] == load_buyer_config().min_quotes
    assert detail["outgoing"]["po"] is None


def test_approved_by_becomes_an_explicit_line_of_the_request():
    from procurement_agent.models import InboundDocument
    from procurement_agent.web.api import _with_approval

    doc = InboundDocument(source_format="txt", file_name="pasted text", text="3 laptops")
    assert _with_approval(lambda: doc, "  ", "Alexis")() is doc
    text = _with_approval(lambda: doc, "Laura Méndez, sales manager", "Alexis")().text
    assert text.endswith(
        "Requisition approval: APPROVED by Laura Méndez, sales manager "
        "(stated by Alexis in the app)."
    )
