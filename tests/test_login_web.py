"""V1-04: sign-in in the web app, one company per session, Team page, email routed by mailbox."""

import pytest
from fastapi.testclient import TestClient
from test_mail_inbound import _form

from procurement_agent import auth
from procurement_agent.accounts import FileAccounts, Role
from procurement_agent.server import create_app
from procurement_agent.store import CaseStore, store_for


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Runtime folder = tmp_path, so the app, the config and the accounts all use it."""
    monkeypatch.setenv("PROCURE_RUNTIME_DIR", str(tmp_path))
    accounts = FileAccounts(tmp_path)
    auth.create_organization(accounts, "default", "Demo Manufacturing Group", "pa-alexis",
                             "alexphyt@gmail.com", "Alexis")  # fmt: skip
    auth.create_organization(accounts, "beta", "Beta Foods", "pa-beta", "bea@beta.example", "Bea")
    return tmp_path, accounts


def _client(root, llm=None):
    from test_email_intake import FakeLLM

    fake = llm or FakeLLM()
    app = create_app(store=CaseStore(root), llm_factory=lambda: fake, auth=True)
    return TestClient(app)


def _sign_in(client, root, email):
    assert client.post("/api/auth/request-link", json={"email": email}).status_code == 200
    mail = sorted((root / "accounts" / "outbox").glob(f"*_{email}.txt"))[-1].read_text()
    link = next(line for line in mail.splitlines() if "/auth/verify?token=" in line)
    response = client.get(link.split("8000", 1)[1], follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/ui/#/"
    return client


def test_without_a_session_the_api_answers_401(env):
    root, _ = env
    client = _client(root)
    assert client.get("/api/board").status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    # The page itself is public: it shows the sign-in form.
    assert client.get("/app", follow_redirects=False).headers["location"] == "/ui/"
    assert client.get("/health").status_code == 200


def test_sign_in_me_and_log_out(env):
    root, _ = env
    client = _sign_in(_client(root), root, "alexphyt@gmail.com")
    me = client.get("/api/auth/me").json()
    assert (me["name"], me["company"], me["role"]) == (
        "Alexis",
        "Demo Manufacturing Group",
        "admin",
    )
    assert client.get("/api/board").status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/board").status_code == 401


def test_unknown_address_gets_the_same_answer_and_no_link(env):
    root, _ = env
    client = _client(root)
    answer = client.post("/api/auth/request-link", json={"email": "who@nowhere.example"})
    assert answer.status_code == 200 and "If this address has access" in answer.json()["status"]
    assert not (root / "accounts" / "outbox").exists()


def test_a_bad_link_goes_back_to_the_sign_in_page(env):
    root, _ = env
    response = _client(root).get("/auth/verify?token=forged", follow_redirects=False)
    assert response.headers["location"] == "/ui/#/login?expired=1"


def test_each_company_sees_only_its_cases_and_decisions_carry_the_member(env):
    root, _ = env
    alexis = _sign_in(_client(root), root, "alexphyt@gmail.com")
    text = "Solicitud PR-26-9101: 40 cajas de guantes de nitrilo para Monterrey / Plant 02"
    assert alexis.post("/api/requests", data={"text": text}).status_code == 200
    assert [c["case_id"] for c in alexis.get("/api/board").json()["cards"]] == ["PR-26-9101"]
    bea = _sign_in(_client(root), root, "bea@beta.example")
    assert bea.get("/api/board").json()["cards"] == []
    assert bea.get("/api/cases/PR-26-9101").status_code == 404
    assert alexis.post("/api/cases/PR-26-9101/approve-rfq").status_code == 200
    events = CaseStore(root).read_audit("PR-26-9101")
    assert any(e.event == "rfq_approved" and e.actor == "Alexis" for e in events)


def test_team_page_is_for_admins(env):
    root, accounts = env
    admin = _sign_in(_client(root), root, "alexphyt@gmail.com")
    invited = admin.post(
        "/api/team/invite", json={"email": "luis@demo.example", "name": "Luis", "role": "buyer"}
    )
    assert invited.status_code == 200
    luis = _sign_in(_client(root), root, "luis@demo.example")  # the invitation is a login link
    team = luis.get("/api/team").json()
    assert not team["is_admin"] and len(team["members"]) == 2
    refused = luis.post("/api/team/invite", json={"email": "x@demo.example", "name": "X"})
    assert refused.status_code == 403
    me = next(m for m in team["members"] if m["email"] == "alexphyt@gmail.com")
    assert admin.post(f"/api/team/{me['id']}", json={"role": "buyer"}).status_code == 409
    assert {m.role for m in accounts.members("default")} == {Role.ADMIN, Role.BUYER}


def test_email_to_a_company_mailbox_lands_in_that_company(env, monkeypatch):
    root, _ = env
    monkeypatch.setenv("MAILGUN_WEBHOOK_SIGNING_KEY", "test-signing-key")
    client = _client(root)
    form = _form("pa-beta@quoly.app", sender="codeandalex@gmail.com")
    body = "Necesitamos 40 cajas de guantes para Monterrey / Plant 02."
    form |= {"subject": "Solicitud PR-26-9101 guantes", "body-plain": body}
    answer = client.post("/webhooks/mailgun/inbound", data=form)
    assert answer.status_code == 200 and answer.json()["status"] == "stored"
    assert [c.case_id for c in store_for(root, "beta").list_cases()] == ["PR-26-9101"]
    assert CaseStore(root).list_cases() == []  # not in the first company


def test_switching_company(env):
    root, accounts = env
    from procurement_agent.accounts import Member

    accounts.save_member(
        Member(id="", organization_id="beta", email="alexphyt@gmail.com", name="Alexis")
    )
    client = _sign_in(_client(root), root, "alexphyt@gmail.com")
    me = client.get("/api/auth/me").json()
    # Signed in where they are admin first; then the other company by name.
    assert me["company"] == "Demo Manufacturing Group"
    assert [c["name"] for c in me["companies"]] == ["Demo Manufacturing Group", "Beta Foods"]
    assert client.post("/api/auth/switch", json={"organization_id": "beta"}).status_code == 200
    assert client.get("/api/auth/me").json()["company"] == "Beta Foods"
    assert client.post("/api/auth/switch", json={"organization_id": "zzz"}).status_code == 403


def test_without_auth_the_app_works_as_before(tmp_path):
    client = TestClient(create_app(store=CaseStore(tmp_path)))
    assert client.get("/api/board").status_code == 200
    assert client.get("/api/auth/me").json()["auth"] is False
