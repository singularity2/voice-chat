"""BrightIdea OAuth 2.1 client (Authorization Code + PKCE, dynamic registration).

The backend acts as a public OAuth client on behalf of each browser user so that
BrightIdea MCP tool calls run as that user. Discovery metadata and the dynamically
registered client_id are fetched once and cached in memory.
"""

import base64
import hashlib
import logging
import os
import secrets
from dataclasses import dataclass

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# Derived from brightidea_mcp_url's origin: the OAuth server lives at the host root.
_DISCOVERY_PATH = "/.well-known/oauth-authorization-server"


@dataclass
class OAuthMetadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str | None
    revocation_endpoint: str | None


@dataclass
class Tokens:
    access_token: str
    refresh_token: str | None
    expires_at: float | None  # epoch seconds, None if unknown


def _origin(url: str) -> str:
    parts = httpx.URL(url)
    return f"{parts.scheme}://{parts.host}" + (f":{parts.port}" if parts.port else "")


def redirect_uri(origin: str | None = None) -> str:
    base = (origin or settings.public_base_url).rstrip("/")
    return f"{base}/oauth/brightidea/callback"


class BrightIdeaOAuth:
    def __init__(self):
        self._metadata: OAuthMetadata | None = None
        # One dynamically-registered client per redirect_uri (origin), cached in memory.
        self._client_ids: dict[str, str] = {}

    async def _get_metadata(self) -> OAuthMetadata:
        if self._metadata is None:
            url = _origin(settings.brightidea_mcp_url) + _DISCOVERY_PATH
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                data = resp.json()
            self._metadata = OAuthMetadata(
                issuer=data["issuer"],
                authorization_endpoint=data["authorization_endpoint"],
                token_endpoint=data["token_endpoint"],
                registration_endpoint=data.get("registration_endpoint"),
                revocation_endpoint=data.get("revocation_endpoint"),
            )
            logger.info("BrightIdea OAuth metadata loaded from %s", url)
        return self._metadata

    async def _get_client_id(self, redirect: str) -> str:
        cached = self._client_ids.get(redirect)
        if cached is not None:
            return cached
        meta = await self._get_metadata()
        if not meta.registration_endpoint:
            raise RuntimeError("BrightIdea OAuth has no registration_endpoint")
        payload = {
            "client_name": "Voice Chat",
            "redirect_uris": [redirect],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": settings.brightidea_oauth_scope,
        }
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(meta.registration_endpoint, json=payload)
            resp.raise_for_status()
            data = resp.json()
        client_id = data["client_id"]
        self._client_ids[redirect] = client_id
        logger.info("BrightIdea OAuth client registered for redirect_uri %s", redirect)
        return client_id

    @staticmethod
    def _new_pkce() -> tuple[str, str]:
        """Return (code_verifier, code_challenge) using S256."""
        verifier = base64.urlsafe_b64encode(os.urandom(64)).rstrip(b"=").decode("ascii")
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return verifier, challenge

    async def build_authorization_url(self, origin: str | None = None) -> tuple[str, str, str]:
        """Return (authorize_url, state, code_verifier) for a new login attempt."""
        meta = await self._get_metadata()
        redirect = redirect_uri(origin)
        client_id = await self._get_client_id(redirect)
        verifier, challenge = self._new_pkce()
        state = secrets.token_urlsafe(32)
        params = httpx.QueryParams(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect,
                "scope": settings.brightidea_oauth_scope,
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "resource": settings.brightidea_mcp_url,
            }
        )
        url = f"{meta.authorization_endpoint}?{params}"
        return url, state, verifier

    async def exchange_code(
        self, code: str, code_verifier: str, origin: str | None = None
    ) -> Tokens:
        meta = await self._get_metadata()
        redirect = redirect_uri(origin)
        client_id = await self._get_client_id(redirect)
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect,
            "client_id": client_id,
            "code_verifier": code_verifier,
            "resource": settings.brightidea_mcp_url,
        }
        return await self._token_request(meta.token_endpoint, data)

    async def refresh(self, refresh_token: str, origin: str | None = None) -> Tokens:
        meta = await self._get_metadata()
        redirect = redirect_uri(origin)
        client_id = await self._get_client_id(redirect)
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "resource": settings.brightidea_mcp_url,
        }
        return await self._token_request(meta.token_endpoint, data)

    @staticmethod
    async def _token_request(token_endpoint: str, data: dict) -> Tokens:
        import time

        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(token_endpoint, data=data)
            resp.raise_for_status()
            payload = resp.json()
        expires_in = payload.get("expires_in")
        expires_at = time.time() + float(expires_in) if expires_in else None
        return Tokens(
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token", data.get("refresh_token")),
            expires_at=expires_at,
        )


oauth = BrightIdeaOAuth()
