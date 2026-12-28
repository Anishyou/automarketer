"""POST /v1/auth/signup | /login | /logout and GET /v1/me (FR-A1, FR-A2)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import AfterValidator, BaseModel, Field

from app.api.deps import SESSION_COOKIE, Db, auth_ip_limit, current_session, current_user
from app.domain.accounts import Role, User, UserSession, normalize_email
from app.services import auth
from app.services.auth import SESSION_TTL

router = APIRouter(prefix="/v1")


class Credentials(BaseModel):
    email: Annotated[str, AfterValidator(normalize_email)]
    password: str = Field(min_length=10, max_length=256)


class MembershipOut(BaseModel):
    workspace_id: uuid.UUID
    workspace_name: str
    role: Role
    delete_after: datetime | None  # set: its deletion is planned (FR-L5)


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    memberships: list[MembershipOut]


async def me_out(db: Db, user: User) -> MeOut:
    rows = await auth.memberships(db, user.id)
    memberships = [
        MembershipOut(workspace_id=w, workspace_name=n, role=r, delete_after=d)
        for w, n, r, d in rows
    ]
    return MeOut(id=user.id, email=user.email, memberships=memberships)


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


@router.post("/auth/signup", status_code=201, dependencies=[Depends(auth_ip_limit)])
async def signup(body: Credentials, db: Db, response: Response) -> MeOut:
    user, token = await auth.signup(db, body.email, body.password)
    set_session_cookie(response, token)
    return await me_out(db, user)


@router.post("/auth/login", dependencies=[Depends(auth_ip_limit)])
async def login(body: Credentials, db: Db, response: Response) -> MeOut:
    user, token = await auth.login(db, body.email, body.password)
    set_session_cookie(response, token)
    return await me_out(db, user)


@router.post("/auth/logout", status_code=204)
async def logout(db: Db, session: Annotated[UserSession, Depends(current_session)]) -> Response:
    await auth.logout(db, session)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


@router.get("/me")
async def me(db: Db, user: Annotated[User, Depends(current_user)]) -> MeOut:
    return await me_out(db, user)
