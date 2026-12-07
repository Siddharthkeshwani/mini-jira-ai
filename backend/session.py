from typing import Annotated

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, SecretStr, StringConstraints

from .auth import bearer

router = APIRouter(prefix="/auth", tags=["Authentication"])
COOKIE_NAME = "relay_refresh"
COOKIE_PATH = "/api/auth"
NO_STORE = {"Cache-Control": "no-store"}


class PasswordLogin(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)]
    password: SecretStr


class AccessSession(BaseModel):
    access_token: str


class SupabaseSession(AccessSession):
    refresh_token: SecretStr


def auth_upstream(request: Request) -> tuple[str, dict[str, str]]:
    settings = request.app.state.settings
    if settings.supabase_url is None or settings.supabase_publishable_key is None:
        raise HTTPException(503, "Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in the backend environment.")
    base_url = str(settings.supabase_url).rstrip("/")
    return f"{base_url}/auth/v1", {"apikey": settings.supabase_publishable_key.get_secret_value()}


async def exchange_token(request: Request, grant: str, payload: dict[str, str]) -> SupabaseSession:
    base_url, headers = auth_upstream(request)
    try:
        upstream = await request.app.state.auth_client.post(
            f"{base_url}/token", params={"grant_type": grant}, headers=headers, json=payload
        )
    except httpx.RequestError as exc:
        raise HTTPException(503, "Sign-in is temporarily unavailable. Try again.") from exc
    if upstream.status_code == 429:
        raise HTTPException(429, "Too many attempts. Wait a moment and try again.")
    if upstream.status_code in (400, 401, 403, 422):
        message = "Check your email and password." if grant == "password" else "Your session has expired."
        raise HTTPException(401, message)
    if not upstream.is_success:
        raise HTTPException(502, "Supabase could not complete the sign-in request.")
    try:
        session = SupabaseSession.model_validate(upstream.json())
    except ValueError as exc:
        raise HTTPException(502, "Supabase returned an invalid session.") from exc
    if not session.access_token or not session.refresh_token.get_secret_value():
        raise HTTPException(502, "Supabase returned an incomplete session.")
    return session


def set_session(response: Response, request: Request, session: SupabaseSession) -> AccessSession:
    response.headers.update(NO_STORE)
    response.set_cookie(
        COOKIE_NAME,
        session.refresh_token.get_secret_value(),
        path=COOKIE_PATH,
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="strict",
    )
    return AccessSession(access_token=session.access_token)


def clear_session(request: Request) -> Response:
    response = Response(status_code=204, headers=NO_STORE)
    response.delete_cookie(
        COOKIE_NAME, path=COOKIE_PATH, secure=request.url.scheme == "https", httponly=True, samesite="strict"
    )
    return response


@router.post("/login")
async def login(body: PasswordLogin, request: Request, response: Response) -> AccessSession:
    password = body.password.get_secret_value()
    if not password or len(password) > 4096:
        raise HTTPException(422, "Enter a valid password.")
    session = await exchange_token(request, "password", {"email": body.email, "password": password})
    return set_session(response, request, session)


@router.post("/session", response_model=AccessSession, responses={204: {"description": "No active session"}})
async def restore_session(
    request: Request,
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> AccessSession | Response:
    if refresh_token is None:
        return Response(status_code=204, headers=NO_STORE)
    try:
        session = await exchange_token(request, "refresh_token", {"refresh_token": refresh_token})
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        return clear_session(request)
    return set_session(response, request, session)


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    settings = request.app.state.settings
    if credentials is not None and settings.supabase_url is not None and settings.supabase_publishable_key is not None:
        base_url, headers = auth_upstream(request)
        try:
            await request.app.state.auth_client.post(
                f"{base_url}/logout",
                params={"scope": "local"},
                headers={**headers, "Authorization": f"Bearer {credentials.credentials}"},
            )
        except httpx.RequestError:
            # The browser session can still be cleared when Supabase is unreachable.
            pass
    return clear_session(request)
