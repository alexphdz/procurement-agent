"""Companies, members, login links and sessions (V1-04). Same interface on JSON files
(`FileAccounts`, tests and the app without DATABASE_URL) and PostgreSQL (`db.accounts`).
Tokens are random and only their SHA-256 is stored."""

import fcntl
import hashlib
import json
import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field

LINK_LIFETIME = timedelta(minutes=15)
SESSION_LIFETIME = timedelta(days=30)
LINKS_PER_HOUR = 5
ORG_ID = re.compile(r"[a-z0-9][a-z0-9-]{1,62}")


class Role(StrEnum):
    ADMIN = "admin"
    BUYER = "buyer"


class Organization(BaseModel):
    id: str
    name: str
    mailbox: str | None = None  # local part of its inbound address, e.g. "pa-acme"
    settings: dict[str, Any] = Field(default_factory=dict)  # buyer.json content; {} = defaults
    active: bool = True


class Member(BaseModel):
    """One person in one company (the same email may be a member of several companies)."""

    id: str
    organization_id: str
    email: str
    name: str
    role: Role = Role.BUYER
    active: bool = True

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN


class AccountError(ValueError):
    """A refused account operation, with a reason the person can act on."""


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def normal_email(email: str) -> str:
    return email.strip().casefold()


class Accounts(Protocol):
    def organizations(self) -> list[Organization]: ...
    def organization(self, org_id: str) -> Organization | None: ...
    def organization_by_mailbox(self, mailbox: str) -> Organization | None: ...
    def save_organization(self, org: Organization) -> Organization: ...
    def members(self, org_id: str) -> list[Member]: ...
    def member(self, member_id: str) -> Member | None: ...
    def members_by_email(self, email: str) -> list[Member]: ...
    def save_member(self, member: Member) -> Member: ...
    def create_login_link(self, email: str, now: datetime) -> str: ...
    def links_since(self, email: str, since: datetime) -> int: ...
    def use_login_link(self, token: str, now: datetime) -> str | None: ...
    def create_session(self, member_id: str, now: datetime) -> str: ...
    def session_member(self, token: str, now: datetime) -> Member | None: ...
    def switch_session(self, token: str, member_id: str) -> None: ...
    def delete_session(self, token: str) -> None: ...


class FileAccounts:
    """accounts/*.json under the installation's runtime folder (not per company)."""

    def __init__(self, root: Path):
        self.folder = Path(root) / "accounts"

    @contextmanager
    def _data(self, name: str) -> Iterator[dict]:
        """Read-modify-write of one JSON file under an exclusive file lock."""
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{name}.json"
        with (self.folder / f"{name}.lock").open("w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            yield data
            path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")

    def _read(self, name: str) -> dict:
        path = self.folder / f"{name}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    # Companies
    def organizations(self) -> list[Organization]:
        return sorted(
            (Organization(**o) for o in self._read("organizations").values()), key=lambda o: o.name
        )

    def organization(self, org_id: str) -> Organization | None:
        data = self._read("organizations").get(org_id)
        return Organization(**data) if data else None

    def organization_by_mailbox(self, mailbox: str) -> Organization | None:
        wanted = mailbox.casefold()
        return next((o for o in self.organizations() if (o.mailbox or "") == wanted), None)

    def save_organization(self, org: Organization) -> Organization:
        _check_organization(org, self)
        with self._data("organizations") as data:
            data[org.id] = org.model_dump()
        return org

    # Members
    def members(self, org_id: str) -> list[Member]:
        rows = self._read("members").values()
        return sorted(
            (Member(**m) for m in rows if m["organization_id"] == org_id), key=lambda m: m.email
        )

    def member(self, member_id: str) -> Member | None:
        data = self._read("members").get(str(member_id))
        return Member(**data) if data else None

    def members_by_email(self, email: str) -> list[Member]:
        wanted = normal_email(email)
        return [Member(**m) for m in self._read("members").values() if m["email"] == wanted]

    def save_member(self, member: Member) -> Member:
        member = member.model_copy(update={"email": normal_email(member.email)})
        with self._data("members") as data:
            same = next(
                (
                    m
                    for m in data.values()
                    if m["organization_id"] == member.organization_id
                    and m["email"] == member.email
                    and m["id"] != member.id
                ),
                None,
            )
            if same is not None:
                raise AccountError(f"{member.email} is already a member of this company")
            if not member.id:
                member.id = str(max((int(k) for k in data), default=0) + 1)
            data[member.id] = member.model_dump()
        return member

    # Login links
    def create_login_link(self, email: str, now: datetime) -> str:
        token = new_token()
        with self._data("links") as data:
            data[token_hash(token)] = {
                "email": normal_email(email),
                "created_at": now.isoformat(),
                "expires_at": (now + LINK_LIFETIME).isoformat(),
                "used_at": None,
            }
        return token

    def links_since(self, email: str, since: datetime) -> int:
        wanted = normal_email(email)
        return sum(
            1
            for link in self._read("links").values()
            if link["email"] == wanted and datetime.fromisoformat(link["created_at"]) >= since
        )

    def use_login_link(self, token: str, now: datetime) -> str | None:
        with self._data("links") as data:
            link = data.get(token_hash(token))
            if link is None or link["used_at"] or datetime.fromisoformat(link["expires_at"]) < now:
                return None
            link["used_at"] = now.isoformat()
            return link["email"]

    # Sessions
    def create_session(self, member_id: str, now: datetime) -> str:
        token = new_token()
        with self._data("sessions") as data:
            data[token_hash(token)] = {
                "member_id": str(member_id),
                "expires_at": (now + SESSION_LIFETIME).isoformat(),
            }
        return token

    def session_member(self, token: str, now: datetime) -> Member | None:
        session = self._read("sessions").get(token_hash(token))
        if session is None or datetime.fromisoformat(session["expires_at"]) < now:
            return None
        member = self.member(session["member_id"])
        return member if member is not None and member.active else None

    def switch_session(self, token: str, member_id: str) -> None:
        with self._data("sessions") as data:
            if token_hash(token) in data:
                data[token_hash(token)]["member_id"] = str(member_id)

    def delete_session(self, token: str) -> None:
        with self._data("sessions") as data:
            data.pop(token_hash(token), None)


def _check_organization(org: Organization, accounts: Accounts) -> None:
    if not ORG_ID.fullmatch(org.id):
        raise AccountError("Company id: lowercase letters, digits and dashes (e.g. acme)")
    if org.mailbox:
        org.mailbox = org.mailbox.strip().casefold()
        other = accounts.organization_by_mailbox(org.mailbox)
        if other is not None and other.id != org.id:
            raise AccountError(f"Mailbox {org.mailbox} already belongs to {other.name}")


def open_accounts(root: Path | str | None = None) -> Accounts:
    """PostgreSQL when DATABASE_URL is set, otherwise JSON files (like open_store)."""
    from procurement_agent.db.engine import database_url
    from procurement_agent.store import base_runtime_dir

    url = database_url()
    if url:
        from procurement_agent.db.accounts import PgAccounts

        return PgAccounts(url)
    return FileAccounts(base_runtime_dir(root))
