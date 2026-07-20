"""BrightIdea OAuth 2.1 client (Authorization Code + PKCE, dynamic registration).

Uses an ephemeral HTTP server on 127.0.0.1 for the OAuth callback, matching how
mcp-remote / Claude Code handles the flow. This makes BrightIdea show the native
tenant selector instead of a manual-entry form.
"""

import asyncio
import base64
import hashlib
import logging
import os
import secrets
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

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


class BrightIdeaOAuth:
    def __init__(self):
        self._metadata: OAuthMetadata | None = None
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

    async def _get_client_id(self, redirect_uri: str) -> str:
        cached = self._client_ids.get(redirect_uri)
        if cached is not None:
            return cached
        meta = await self._get_metadata()
        if not meta.registration_endpoint:
            raise RuntimeError("BrightIdea OAuth has no registration_endpoint")
        payload = {
            "client_name": "Voice Chat",
            "redirect_uris": [redirect_uri],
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
        self._client_ids[redirect_uri] = client_id
        logger.info("BrightIdea OAuth client registered for redirect_uri %s", redirect_uri)
        return client_id

    @staticmethod
    def _new_pkce() -> tuple[str, str]:
        verifier = base64.urlsafe_b64encode(os.urandom(64)).rstrip(b"=").decode("ascii")
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return verifier, challenge

    async def build_authorization_url(self, redirect_uri: str) -> tuple[str, str, str]:
        """Return (authorize_url, state, code_verifier) for a new login attempt."""
        meta = await self._get_metadata()
        client_id = await self._get_client_id(redirect_uri)
        verifier, challenge = self._new_pkce()
        state = secrets.token_urlsafe(32)
        params = httpx.QueryParams(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "scope": settings.brightidea_oauth_scope,
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "resource": settings.brightidea_mcp_url,
            }
        )
        url = f"{meta.authorization_endpoint}?{params}"
        return url, state, verifier

    async def exchange_code(self, code: str, code_verifier: str, redirect_uri: str) -> Tokens:
        meta = await self._get_metadata()
        client_id = await self._get_client_id(redirect_uri)
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": code_verifier,
            "resource": settings.brightidea_mcp_url,
        }
        return await self._token_request(meta.token_endpoint, data)

    async def refresh(self, refresh_token: str, redirect_uri: str) -> Tokens:
        meta = await self._get_metadata()
        client_id = await self._get_client_id(redirect_uri)
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "resource": settings.brightidea_mcp_url,
        }
        return await self._token_request(meta.token_endpoint, data)

    @staticmethod
    async def _token_request(token_endpoint: str, data: dict) -> Tokens:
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


class OAuthCallbackServer:
    """Ephemeral HTTP server on 127.0.0.1 to receive the OAuth callback.

    Mimics the mcp-remote pattern so BrightIdea shows the native tenant selector.
    """

    def __init__(self):
        self._code_future: asyncio.Future[tuple[str, str]] | None = None
        self._server: asyncio.Server | None = None
        self.port: int = 0
        self.redirect_uri: str = ""
        self._verifier: str = ""
        self._state: str = ""

    async def start(self) -> tuple[str, str]:
        """Start the server and return (authorization_url, redirect_uri)."""
        self._code_future = asyncio.get_event_loop().create_future()
        self._server = await asyncio.start_server(
            self._handle_connection, "127.0.0.1", 0
        )
        sock = self._server.sockets[0]
        self.port = sock.getsockname()[1]
        self.redirect_uri = f"http://127.0.0.1:{self.port}/oauth/callback"

        url, self._state, self._verifier = await oauth.build_authorization_url(self.redirect_uri)
        logger.info("OAuth callback server listening on %s", self.redirect_uri)
        return url, self.redirect_uri

    async def wait_for_code(self, timeout: float = 300) -> Tokens:
        """Block until the callback arrives or timeout. Returns tokens."""
        assert self._code_future is not None
        try:
            code, state = await asyncio.wait_for(self._code_future, timeout=timeout)
        finally:
            await self.stop()
        if state != self._state:
            raise ValueError("OAuth state mismatch")
        return await oauth.exchange_code(code, self._verifier, self.redirect_uri)

    async def _handle_connection(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ):
        try:
            request_line = await asyncio.wait_for(reader.readline(), timeout=10)
            # Drain remaining headers (we don't need them).
            while True:
                line = await reader.readline()
                if line in (b"\r\n", b"\n", b""):
                    break

            path = request_line.decode().split(" ")[1] if request_line else ""
            parsed = urlparse(path)
            params = parse_qs(parsed.query)

            error = params.get("error", [None])[0]
            code = params.get("code", [None])[0]
            state = params.get("state", [None])[0]

            if error:
                html = self._result_html(False, f"Authorization denied ({error})")
                if self._code_future and not self._code_future.done():
                    self._code_future.set_exception(RuntimeError(f"OAuth denied: {error}"))
            elif code and state:
                html = self._result_html(True, "Logged in to BrightIdea")
                if self._code_future and not self._code_future.done():
                    self._code_future.set_result((code, state))
            else:
                html = self._result_html(False, "Missing code or state")

            body = html.encode()
            response = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: text/html; charset=utf-8\r\n"
                f"Content-Length: {len(body)}\r\n"
                f"Connection: close\r\n"
                f"\r\n"
            ).encode() + body
            writer.write(response)
            await writer.drain()
        except Exception as e:
            logger.debug("OAuth callback connection error: %s", e)
        finally:
            writer.close()

    async def stop(self):
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    @staticmethod
    def _result_html(success: bool, message: str) -> str:
        status = "Success" if success else "Failed"
        return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>BrightIdea Login</title></head>
<body style="font-family:system-ui;background:#0a0a0f;color:#e0e0e0;text-align:center;padding-top:3rem;">
<p>{status}: {message}</p>
<p>You can close this window.</p>
<script>setTimeout(function(){{ window.close(); }}, 1500);</script>
</body></html>"""
