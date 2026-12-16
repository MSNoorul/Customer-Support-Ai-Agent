"""Bearer-token authentication (FR-01): identity comes from the token's sub, never from the
request body or the message text."""

from dataclasses import dataclass
from uuid import UUID

import jwt
from fastapi import Request

from app.auth.jwks import KeySource
from app.errors import ForbiddenRole, Unauthenticated

ROLE_CUSTOMER = "CUSTOMER"


@dataclass(frozen=True)
class Principal:
    sub: UUID
    roles: frozenset[str]


class TokenVerifier:
    def __init__(self, keys: KeySource, issuer: str, audience: str) -> None:
        self._keys = keys
        self._issuer = issuer
        self._audience = audience

    async def verify(self, token: str) -> Principal:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise Unauthenticated() from exc
        if header.get("alg") != "RS256":
            raise Unauthenticated()
        key = await self._keys.key(str(header.get("kid", "")))
        if key is None:
            raise Unauthenticated()
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                leeway=30,
                # PyJWT only checks exp when present; a token without it must not live forever.
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
            sub = UUID(str(claims["sub"]))  # a non-UUID sub is a 401, not a database error
        except (jwt.PyJWTError, ValueError) as exc:
            raise Unauthenticated() from exc
        roles = claims.get("roles")
        if not isinstance(roles, list):
            raise Unauthenticated()
        return Principal(sub=sub, roles=frozenset(str(r) for r in roles))


async def require_customer(request: Request) -> Principal:
    """FastAPI dependency for customer endpoints."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthenticated()
    principal = await request.app.state.verifier.verify(token.strip())
    if ROLE_CUSTOMER not in principal.roles:
        raise ForbiddenRole()
    return principal
