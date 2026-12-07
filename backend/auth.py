from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWKClientConnectionError, PyJWTError
from pydantic import HttpUrl, SecretStr

bearer = HTTPBearer(auto_error=False, scheme_name="SupabaseBearer", bearerFormat="JWT")


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    user_id: UUID
    role: str


class SupabaseAuth:
    def __init__(self, project_url: HttpUrl, legacy_secret: SecretStr | None):
        self.issuer = f"{str(project_url).rstrip('/')}/auth/v1"
        self.jwks = PyJWKClient(f"{self.issuer}/.well-known/jwks.json", timeout=3)
        self.legacy_secret = legacy_secret

    def verify(self, token: str) -> AuthenticatedUser:
        header = jwt.get_unverified_header(token)
        algorithm = header.get("alg")
        if algorithm == "HS256" and self.legacy_secret is not None:
            key = self.legacy_secret.get_secret_value()
        elif algorithm in ("ES256", "RS256"):
            key_id = header.get("kid")
            if not isinstance(key_id, str) or not key_id:
                raise InvalidTokenError("Missing signing key ID")
            key = self.jwks.get_signing_key(key_id)
            if key.algorithm_name != algorithm:
                raise InvalidTokenError("Signing key does not match the token algorithm")
        else:
            raise InvalidTokenError("Unsupported signing algorithm")

        claims = jwt.decode(
            token,
            key,
            algorithms=[algorithm],
            audience="authenticated",
            issuer=self.issuer,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "role"]},
        )
        if claims["role"] != "authenticated":
            raise InvalidTokenError("Expected a Supabase user access token")
        try:
            user_id = UUID(claims["sub"])
        except (TypeError, ValueError) as exc:
            raise InvalidTokenError("Invalid user ID") from exc

        role = claims.get("user_role")
        app_metadata = claims.get("app_metadata")
        if role is None and isinstance(app_metadata, dict):
            role = app_metadata.get("role")
        if role is None:
            role = claims["role"]
        if not isinstance(role, str) or not role.strip():
            raise InvalidTokenError("Invalid application role")

        return AuthenticatedUser(user_id=user_id, role=role)


def require_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AuthenticatedUser:
    challenge = {"WWW-Authenticate": "Bearer"}
    if credentials is None:
        raise HTTPException(401, "A Supabase bearer access token is required.", headers=challenge)

    auth: SupabaseAuth | None = request.app.state.supabase_auth
    if auth is None:
        raise HTTPException(503, "Set SUPABASE_URL in the backend environment.")
    try:
        return auth.verify(credentials.credentials)
    except PyJWKClientConnectionError as exc:
        raise HTTPException(503, "Supabase signing keys are temporarily unavailable.") from exc
    except PyJWTError as exc:
        raise HTTPException(401, "The Supabase access token is invalid or expired.", headers=challenge) from exc


CurrentUser = Annotated[AuthenticatedUser, Depends(require_user)]


def optional_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AuthenticatedUser | None:
    return require_user(request, credentials) if credentials is not None else None


OptionalUser = Annotated[AuthenticatedUser | None, Depends(optional_user)]
