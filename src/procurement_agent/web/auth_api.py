"""Sign-in, sessions and the Team page (V1-04). A session cookie protects everything under /api
except /api/auth/*; each request then runs in the member's company (tenancy)."""

from collections.abc import Callable
from datetime import UTC, datetime
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from procurement_agent import auth
from procurement_agent.accounts import SESSION_LIFETIME, AccountError, Accounts, Member, Role
from procurement_agent.config import BuyerConfig
from procurement_agent.tenancy import current_member, use_organization

PUBLIC_API = "/api/auth/"


class LinkRequest(BaseModel):
    email: str
    ui: bool = False  # asked from the official UI (/ui): the link lands there


class Switch(BaseModel):
    organization_id: str


class Invite(BaseModel):
    email: str
    name: str
    role: Role = Role.BUYER


class MemberChange(BaseModel):
    role: Role | None = None
    active: bool | None = None


def session_token(cookie_header: str) -> str | None:
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header)
    except Exception:  # a malformed cookie is just "no session"
        return None
    morsel = cookie.get(auth.SESSION_COOKIE)
    return morsel.value if morsel else None


class SessionMiddleware:
    """Pure ASGI: /api/* (but /api/auth/*) needs a valid session; the request then runs in the
    member's company. Without a session: 401 (the UI shows the sign-in page)."""

    def __init__(self, app, get_accounts: Callable[[], Accounts]):
        self.app, self.get_accounts = app, get_accounts

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/") or path.startswith(PUBLIC_API):
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        token = session_token(headers.get("cookie", ""))
        member = self.get_accounts().session_member(token, datetime.now(UTC)) if token else None
        if member is None:
            response = JSONResponse({"detail": "Sign in to continue"}, status_code=401)
            await response(scope, receive, send)
            return
        with use_organization(member.organization_id, member):
            await self.app(scope, receive, send)


def install_auth(
    app: FastAPI,
    get_accounts: Callable[[], Accounts],
    get_config: Callable[[], BuyerConfig],
    outbox: Callable[[], Path],
    enabled: bool,
) -> None:
    if enabled:
        app.add_middleware(SessionMiddleware, get_accounts=get_accounts)
    router = APIRouter()

    def sender() -> auth.LinkSender:
        return auth.email_link_sender(get_config().email, outbox())

    def signed_in(request: Request) -> tuple[str, Member]:
        token = request.cookies.get(auth.SESSION_COOKIE)
        member = get_accounts().session_member(token, datetime.now(UTC)) if token else None
        if member is None:
            raise HTTPException(401, "Sign in to continue")
        return token, member

    def admin() -> Member:
        member = current_member()
        if member is None or not member.is_admin:
            raise HTTPException(403, "Only an admin of the company can do this")
        return member

    @router.get("/api/auth/me")
    def me(request: Request) -> dict[str, Any]:
        if not enabled:
            name = get_config().email.buyer_display_name.split(" — ")[0].strip()
            return {"auth": False, "name": name, "company": get_config().company_name}
        _, member = signed_in(request)
        accounts = get_accounts()
        org = accounts.organization(member.organization_id)
        return {
            "auth": True,
            "name": member.name,
            "email": member.email,
            "role": member.role,
            "company": org.name if org else member.organization_id,
            "organization_id": member.organization_id,
            "companies": [
                {"id": m.organization_id, "name": accounts.organization(m.organization_id).name}
                for m in auth.active_memberships(member.email, accounts)
            ],
        }

    @router.post("/api/auth/request-link")
    def request_link(body: LinkRequest) -> dict[str, str]:
        auth.request_login_link(body.email, get_accounts(), datetime.now(UTC), sender(), ui=body.ui)
        return {"status": "If this address has access, we sent you a sign-in link."}

    @router.get("/auth/verify", include_in_schema=False)
    def verify(token: str, request: Request, ui: int = 0) -> RedirectResponse:
        home = "/ui/#/" if ui else "/app#/"
        signed = auth.sign_in(token, get_accounts(), datetime.now(UTC))
        if signed is None:
            return RedirectResponse(f"{home}login?expired=1", status_code=303)
        session, _ = signed
        response = RedirectResponse(home, status_code=303)
        response.set_cookie(
            auth.SESSION_COOKIE,
            session,
            max_age=int(SESSION_LIFETIME.total_seconds()),
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https" or auth.app_base_url().startswith("https"),
            path="/",
        )
        return response

    @router.post("/api/auth/logout")
    def logout(request: Request) -> JSONResponse:
        token = request.cookies.get(auth.SESSION_COOKIE)
        if token:
            get_accounts().delete_session(token)
        response = JSONResponse({"status": "signed out"})
        response.delete_cookie(auth.SESSION_COOKIE, path="/")
        return response

    @router.post("/api/auth/switch")
    def switch(body: Switch, request: Request) -> dict[str, str]:
        token, member = signed_in(request)
        try:
            auth.switch_company(token, member, body.organization_id, get_accounts())
        except AccountError as error:
            raise HTTPException(403, str(error)) from error
        return {"status": "switched"}

    # Team (admins; protected by the middleware like the rest of /api)
    @router.get("/api/team")
    def team() -> dict[str, Any]:
        member = current_member()
        if member is None:
            raise HTTPException(404, "No team without sign-in")
        members = get_accounts().members(member.organization_id)
        return {
            "is_admin": member.is_admin,
            "me": member.id,
            "members": [m.model_dump(mode="json") for m in members],
        }

    @router.post("/api/team/invite")
    def invite(body: Invite) -> dict[str, Any]:
        try:
            member = auth.invite_member(
                admin(), body.email, body.name, body.role, get_accounts(), datetime.now(UTC),
                sender(),
            )  # fmt: skip
        except AccountError as error:
            raise HTTPException(409, str(error)) from error
        return member.model_dump(mode="json")

    @router.post("/api/team/{member_id}")
    def change(member_id: str, body: MemberChange) -> dict[str, Any]:
        try:
            member = auth.update_member(
                admin(), member_id, get_accounts(), role=body.role, active=body.active
            )
        except AccountError as error:
            raise HTTPException(409, str(error)) from error
        return member.model_dump(mode="json")

    app.include_router(router)
