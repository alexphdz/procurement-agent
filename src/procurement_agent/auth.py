"""Sign-in by email link, sessions, invitations and roles (V1-04). The rules live here; the web
layer only reads the cookie and calls these functions."""

import logging
import os
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from procurement_agent.accounts import (
    LINKS_PER_HOUR,
    AccountError,
    Accounts,
    Member,
    Organization,
    Role,
    normal_email,
)
from procurement_agent.config import EmailMode, EmailSettings

logger = logging.getLogger("uvicorn.error")
SESSION_COOKIE = "procure_session"
LinkSender = Callable[[str, str, str], None]  # (email, link, company names)


def app_base_url() -> str:
    return os.environ.get("APP_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def login_url(token: str, ui: bool = False) -> str:
    """`ui`: the link lands in the official UI (/ui) instead of the current one (/app)."""
    return f"{app_base_url()}/auth/verify?token={token}" + ("&ui=1" if ui else "")


def active_memberships(email: str, accounts: Accounts) -> list[Member]:
    """The companies this person can enter (active member of an active company); those where
    they are admin first, so signing in opens the company they run."""
    found = []
    for member in accounts.members_by_email(email):
        org = accounts.organization(member.organization_id)
        if member.active and org is not None and org.active:
            found.append(member)
    return sorted(found, key=lambda m: (not m.is_admin, _org_name(m, accounts)))


def request_login_link(
    email: str, accounts: Accounts, now: datetime, send: LinkSender, ui: bool = False
) -> bool:
    """Sends a link if the address may sign in. The caller always answers the same way, so the
    page never reveals who is a member. Returns whether a link was sent (for tests and logs)."""
    email = normal_email(email)
    members = active_memberships(email, accounts) if "@" in email else []
    if not members:
        return False
    if accounts.links_since(email, now - timedelta(hours=1)) >= LINKS_PER_HOUR:
        logger.warning("login links: hourly limit reached for %s", email)
        return False
    token = accounts.create_login_link(email, now)
    send(email, login_url(token, ui), ", ".join(_org_name(m, accounts) for m in members))
    return True


def sign_in(token: str, accounts: Accounts, now: datetime) -> tuple[str, Member] | None:
    """A valid, unused, unexpired link → a new session in the person's first company."""
    email = accounts.use_login_link(token, now)
    if email is None:
        return None
    members = active_memberships(email, accounts)
    if not members:
        return None
    return accounts.create_session(members[0].id, now), members[0]


def switch_company(
    session_token: str, member: Member, organization_id: str, accounts: Accounts
) -> Member:
    target = next(
        (
            m
            for m in active_memberships(member.email, accounts)
            if m.organization_id == organization_id
        ),
        None,
    )
    if target is None:
        raise AccountError("You are not a member of that company")
    accounts.switch_session(session_token, target.id)
    return target


def invite_member(
    admin: Member,
    email: str,
    name: str,
    role: Role,
    accounts: Accounts,
    now: datetime,
    send: LinkSender,
) -> Member:
    _require_admin(admin)
    email = normal_email(email)
    if "@" not in email or not name.strip():
        raise AccountError("Name and a valid email are needed")
    existing = next((m for m in accounts.members(admin.organization_id) if m.email == email), None)
    if existing is not None and existing.active:
        raise AccountError(f"{email} is already a member of this company")
    member = accounts.save_member(
        (
            existing or Member(id="", organization_id=admin.organization_id, email=email, name="")
        ).model_copy(update={"name": name.strip(), "role": role, "active": True})
    )
    token = accounts.create_login_link(email, now)
    send(email, login_url(token), _org_name(member, accounts))
    return member


def update_member(
    admin: Member,
    member_id: str,
    accounts: Accounts,
    role: Role | None = None,
    active: bool | None = None,
) -> Member:
    _require_admin(admin)
    member = accounts.member(member_id)
    if member is None or member.organization_id != admin.organization_id:
        raise AccountError("Member not found")
    changed = member.model_copy(
        update={k: v for k, v in {"role": role, "active": active}.items() if v is not None}
    )
    admins = [
        m
        for m in accounts.members(admin.organization_id)
        if m.is_admin and m.active and m.id != member.id
    ]
    if not admins and not (changed.is_admin and changed.active):
        raise AccountError("The company needs at least one active admin")
    return accounts.save_member(changed)


def create_organization(
    accounts: Accounts,
    org_id: str,
    name: str,
    mailbox: str | None,
    admin_email: str,
    admin_name: str,
    settings: dict | None = None,
) -> tuple[Organization, Member]:
    """CLI only (no public sign-up in V1). Also used to name the existing `default` company."""
    org = accounts.organization(org_id) or Organization(id=org_id, name=name)
    org = accounts.save_organization(
        org.model_copy(
            update={
                "name": name,
                "mailbox": mailbox or org.mailbox,
                "settings": settings if settings is not None else org.settings,
            }
        )
    )
    existing = next(
        (m for m in accounts.members(org.id) if m.email == normal_email(admin_email)), None
    )
    admin = accounts.save_member(
        (
            existing or Member(id="", organization_id=org.id, email=admin_email, name=admin_name)
        ).model_copy(update={"role": Role.ADMIN, "active": True, "name": admin_name})
    )
    return org, admin


def _require_admin(member: Member) -> None:
    if not member.is_admin:
        raise PermissionError("Only an admin of the company can do this")


def _org_name(member: Member, accounts: Accounts) -> str:
    org = accounts.organization(member.organization_id)
    return org.name if org else member.organization_id


# --- Login email ---------------------------------------------------------------------------------


def email_link_sender(settings: EmailSettings, outbox: Path) -> LinkSender:
    """Mailgun mode: a real email (members are internal: no test allowlist). Simulated mode: the
    link is written to accounts/outbox and the server log, so sign-in works without email."""

    def send(email: str, link: str, companies: str) -> None:
        text = (
            f"Hello,\n\nUse this link to sign in to the procurement agent ({companies}):\n\n"
            f"{link}\n\nIt works once and expires in 15 minutes. If you did not ask for it, "
            "ignore this email.\n"
        )
        if settings.mode == EmailMode.MAILGUN:
            from procurement_agent.mail.senders import MailgunSender, OutgoingEmail

            MailgunSender.from_env().send(
                OutgoingEmail(
                    from_address=f"{settings.address_prefix}login@{settings.address_domain}",
                    from_name="Procurement agent",
                    to=[email],
                    subject="Your sign-in link",
                    text=text,
                    kind="login",
                    case_id="-",
                    supplier_id="-",
                )
            )
            return
        outbox.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        (outbox / f"{stamp}_{email}.txt").write_text(f"To: {email}\n\n{text}", encoding="utf-8")
        logger.info("sign-in link for %s (simulated email): %s", email, link)

    return send
