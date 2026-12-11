"""Validate access tokens against an explicitly configured OIDC issuer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from jwt import PyJWKClient


@dataclass(frozen=True)
class Identity:
    issuer: str
    subject: str


class TokenVerifier(Protocol):
    def verify(self, token: str) -> Identity: ...


def verify_signed_token(token: str, key: RSAPublicKey, issuer: str, audience: str) -> Identity:
    claims = jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        issuer=issuer,
        audience=audience,
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        leeway=10,
    )
    subject = claims.get("sub")
    if not isinstance(subject, str) or not 1 <= len(subject) <= 255:
        raise jwt.InvalidTokenError("invalid subject")
    if claims.get("token_use", "access") != "access":
        raise jwt.InvalidTokenError("access token required")
    return Identity(issuer=issuer, subject=subject)


class OIDCVerifier:
    def __init__(self, issuer: str, audience: str, jwks_url: str):
        for url in (issuer, jwks_url):
            parsed = urlsplit(url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
            ):
                raise ValueError("OIDC issuer and JWKS endpoint must use HTTPS")
        if not audience or len(issuer) > 512:
            raise ValueError("valid OIDC issuer and audience required")
        self.issuer = issuer
        self.audience = audience
        self.client = PyJWKClient(jwks_url, lifespan=300, timeout=5)

    def verify(self, token: str) -> Identity:
        if len(token) > 16384:
            raise jwt.InvalidTokenError("token too large")
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise jwt.InvalidTokenError("invalid signing header")
        key = self.client.get_signing_key_from_jwt(token)
        if not isinstance(key.key, RSAPublicKey):
            raise jwt.InvalidTokenError("RSA public key required")
        return verify_signed_token(token, key.key, self.issuer, self.audience)
