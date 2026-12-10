"""V1-04: companies, members, login links and sessions — same behaviour on files and PostgreSQL;
and the sign-in rules (auth.py)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from test_storage_contract import POSTGRES, TEST_DB

from procurement_agent import auth
from procurement_agent.accounts import AccountError, FileAccounts, Member, Organization, Role

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


@pytest.fixture(params=["files", "postgres"])
def accounts(request, tmp_path):
    if request.param == "files":
        return FileAccounts(tmp_path)
    if not POSTGRES:
        pytest.skip("local test database not running (docker compose up -d db)")
    from procurement_agent.db.accounts import PgAccounts

    return PgAccounts(TEST_DB)


def _unique(prefix="acme"):
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def company(accounts):
    """A company with one admin (unique ids: the Postgres test database is shared)."""
    org_id = _unique()
    org, admin = auth.create_organization(
        accounts, org_id, "Acme", f"pa-{org_id}", f"ana@{org_id}.example", "Ana"
    )
    return org, admin


class Outbox:
    def __init__(self):
        self.sent = []

    def __call__(self, email, link, companies):
        self.sent.append((email, link, companies))

    @property
    def token(self):
        return self.sent[-1][1].split("token=")[1]


# --- Storage contract -------------------------------------------------------------------------


def test_companies_and_members(accounts, company):
    org, admin = company
    assert accounts.organization(org.id).name == "Acme"
    assert accounts.organization_by_mailbox(org.mailbox.upper()).id == org.id
    assert admin.id and admin.is_admin
    assert [m.email for m in accounts.members(org.id)] == [admin.email]
    assert accounts.member(admin.id).email == admin.email
    with pytest.raises(AccountError, match="already a member"):
        accounts.save_member(Member(id="", organization_id=org.id, email=admin.email, name="X"))


def test_a_mailbox_belongs_to_one_company(accounts, company):
    org, _ = company
    with pytest.raises(AccountError, match="already belongs"):
        accounts.save_organization(Organization(id=_unique("other"), name="O", mailbox=org.mailbox))


def test_links_are_single_use_and_expire(accounts):
    email = f"{_unique('p')}@x.example"
    token = accounts.create_login_link(email, NOW)
    assert accounts.links_since(email, NOW - timedelta(hours=1)) == 1
    assert accounts.use_login_link(token, NOW + timedelta(minutes=14)) == email
    assert accounts.use_login_link(token, NOW + timedelta(minutes=14)) is None  # used
    late = accounts.create_login_link(email, NOW)
    assert accounts.use_login_link(late, NOW + timedelta(minutes=16)) is None  # expired
    assert accounts.use_login_link("forged", NOW) is None


def test_sessions(accounts, company):
    _, admin = company
    token = accounts.create_session(admin.id, NOW)
    assert accounts.session_member(token, NOW + timedelta(days=29)).id == admin.id
    assert accounts.session_member(token, NOW + timedelta(days=31)) is None
    accounts.delete_session(token)
    assert accounts.session_member(token, NOW) is None


# --- Sign-in rules ----------------------------------------------------------------------------


def test_a_member_gets_a_link_and_signs_in(accounts, company):
    org, admin = company
    outbox = Outbox()
    assert auth.request_login_link(admin.email.upper(), accounts, NOW, outbox)
    assert outbox.sent[0][0] == admin.email and "/auth/verify?token=" in outbox.sent[0][1]
    session, member = auth.sign_in(outbox.token, accounts, NOW)
    assert member.id == admin.id and accounts.session_member(session, NOW).id == admin.id
    assert auth.sign_in(outbox.token, accounts, NOW) is None  # the link works once


def test_unknown_or_inactive_people_get_nothing(accounts, company):
    org, admin = company
    outbox = Outbox()
    assert not auth.request_login_link("nobody@x.example", accounts, NOW, outbox)
    accounts.save_member(admin.model_copy(update={"active": False}))
    assert not auth.request_login_link(admin.email, accounts, NOW, outbox)
    assert outbox.sent == []


def test_at_most_five_links_per_hour(accounts, company):
    _, admin = company
    outbox = Outbox()
    results = [auth.request_login_link(admin.email, accounts, NOW, outbox) for _ in range(6)]
    assert results == [True] * 5 + [False]


def test_invite_roles_and_the_last_admin(accounts, company):
    org, admin = company
    outbox = Outbox()
    buyer = auth.invite_member(
        admin, "Luis@Acme.example", "Luis", Role.BUYER, accounts, NOW, outbox
    )
    assert buyer.email == "luis@acme.example" and outbox.sent[-1][0] == buyer.email
    with pytest.raises(PermissionError):
        auth.invite_member(buyer, "x@acme.example", "X", Role.BUYER, accounts, NOW, outbox)
    with pytest.raises(AccountError, match="at least one active admin"):
        auth.update_member(admin, admin.id, accounts, role=Role.BUYER)
    auth.update_member(admin, buyer.id, accounts, role=Role.ADMIN)
    auth.update_member(admin, admin.id, accounts, active=False)  # another admin remains
    assert not accounts.member(admin.id).active


def test_one_person_in_two_companies_can_switch(accounts, company):
    org, admin = company
    other, _ = auth.create_organization(
        accounts, _unique("beta"), "Beta", None, f"boss@{_unique()}.example", "Boss"
    )
    accounts.save_member(
        Member(id="", organization_id=other.id, email=admin.email, name="Ana", role=Role.BUYER)
    )
    outbox = Outbox()
    auth.request_login_link(admin.email, accounts, NOW, outbox)
    assert "Acme" in outbox.sent[0][2] and "Beta" in outbox.sent[0][2]
    session, first = auth.sign_in(outbox.token, accounts, NOW)
    assert first.organization_id == org.id  # "Acme" sorts before "Beta"
    switched = auth.switch_company(session, first, other.id, accounts)
    assert accounts.session_member(session, NOW).id == switched.id
    with pytest.raises(AccountError):
        auth.switch_company(session, first, "not-mine", accounts)
