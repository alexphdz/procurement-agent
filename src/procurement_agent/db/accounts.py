"""PostgreSQL accounts (V1-04): the same methods as `accounts.FileAccounts`."""

from datetime import datetime

from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from procurement_agent.accounts import (
    LINK_LIFETIME,
    SESSION_LIFETIME,
    AccountError,
    Member,
    Organization,
    _check_organization,
    new_token,
    normal_email,
    token_hash,
)
from procurement_agent.db.engine import get_engine
from procurement_agent.db.schema import login_links, organizations, sessions, users


def _org(row) -> Organization:
    return Organization(
        id=row.id,
        name=row.name,
        mailbox=row.mailbox,
        settings=row.settings or {},
        active=row.active,
    )


def _member(row) -> Member:
    return Member(
        id=str(row.id),
        organization_id=row.organization_id,
        email=row.email,
        name=row.name,
        role=row.role,
        active=row.active,
    )


class PgAccounts:
    def __init__(self, url: str):
        self.engine = get_engine(url)

    # Companies
    def organizations(self) -> list[Organization]:
        with self.engine.connect() as db:
            rows = db.execute(select(organizations).order_by(organizations.c.name))
            return [_org(r) for r in rows]

    def organization(self, org_id: str) -> Organization | None:
        with self.engine.connect() as db:
            row = db.execute(select(organizations).where(organizations.c.id == org_id)).first()
            return _org(row) if row else None

    def organization_by_mailbox(self, mailbox: str) -> Organization | None:
        with self.engine.connect() as db:
            row = db.execute(
                select(organizations).where(organizations.c.mailbox == mailbox.casefold())
            ).first()
            return _org(row) if row else None

    def save_organization(self, org: Organization) -> Organization:
        _check_organization(org, self)
        values = org.model_dump()
        with self.engine.begin() as db:
            db.execute(
                pg_insert(organizations)
                .values(**values)
                .on_conflict_do_update(
                    index_elements=[organizations.c.id],
                    set_={k: v for k, v in values.items() if k != "id"},
                )
            )
        return org

    # Members
    def members(self, org_id: str) -> list[Member]:
        with self.engine.connect() as db:
            rows = db.execute(
                select(users).where(users.c.organization_id == org_id).order_by(users.c.email)
            )
            return [_member(r) for r in rows]

    def member(self, member_id: str) -> Member | None:
        if not str(member_id).isdigit():
            return None
        with self.engine.connect() as db:
            row = db.execute(select(users).where(users.c.id == int(member_id))).first()
            return _member(row) if row else None

    def members_by_email(self, email: str) -> list[Member]:
        with self.engine.connect() as db:
            rows = db.execute(select(users).where(users.c.email == normal_email(email)))
            return [_member(r) for r in rows]

    def save_member(self, member: Member) -> Member:
        values = {
            "organization_id": member.organization_id,
            "email": normal_email(member.email),
            "name": member.name,
            "role": str(member.role),
            "active": member.active,
        }
        with self.engine.begin() as db:
            same = db.execute(
                select(users.c.id).where(
                    users.c.organization_id == member.organization_id,
                    users.c.email == values["email"],
                )
            ).first()
            if same is not None and str(same.id) != member.id:
                raise AccountError(f"{values['email']} is already a member of this company")
            if member.id:
                db.execute(update(users).where(users.c.id == int(member.id)).values(**values))
                return member.model_copy(update={"email": values["email"]})
            new_id = db.execute(insert(users).values(**values).returning(users.c.id)).scalar_one()
        return member.model_copy(update={"id": str(new_id), "email": values["email"]})

    # Login links
    def create_login_link(self, email: str, now: datetime) -> str:
        token = new_token()
        with self.engine.begin() as db:
            db.execute(
                insert(login_links).values(
                    token_hash=token_hash(token),
                    email=normal_email(email),
                    created_at=now,
                    expires_at=now + LINK_LIFETIME,
                )
            )
        return token

    def links_since(self, email: str, since: datetime) -> int:
        with self.engine.connect() as db:
            return db.execute(
                select(func.count())
                .select_from(login_links)
                .where(
                    login_links.c.email == normal_email(email), login_links.c.created_at >= since
                )
            ).scalar_one()

    def use_login_link(self, token: str, now: datetime) -> str | None:
        with self.engine.begin() as db:  # one UPDATE: two clicks cannot both succeed
            row = db.execute(
                update(login_links)
                .where(
                    login_links.c.token_hash == token_hash(token),
                    login_links.c.used_at.is_(None),
                    login_links.c.expires_at >= now,
                )
                .values(used_at=now)
                .returning(login_links.c.email)
            ).first()
            return row.email if row else None

    # Sessions
    def create_session(self, member_id: str, now: datetime) -> str:
        token = new_token()
        with self.engine.begin() as db:
            db.execute(
                insert(sessions).values(
                    token_hash=token_hash(token),
                    user_id=int(member_id),
                    created_at=now,
                    expires_at=now + SESSION_LIFETIME,
                )
            )
        return token

    def session_member(self, token: str, now: datetime) -> Member | None:
        with self.engine.connect() as db:
            row = db.execute(
                select(users)
                .join(sessions, sessions.c.user_id == users.c.id)
                .where(sessions.c.token_hash == token_hash(token), sessions.c.expires_at >= now)
            ).first()
        member = _member(row) if row else None
        return member if member is not None and member.active else None

    def switch_session(self, token: str, member_id: str) -> None:
        with self.engine.begin() as db:
            db.execute(
                update(sessions)
                .where(sessions.c.token_hash == token_hash(token))
                .values(user_id=int(member_id))
            )

    def delete_session(self, token: str) -> None:
        with self.engine.begin() as db:
            db.execute(sessions.delete().where(sessions.c.token_hash == token_hash(token)))
