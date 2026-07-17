"""Per-browser user session registry, keyed by the `sid` cookie.

Holds each user's in-flight OAuth state and (once logged in) their BrightIdea tokens
and live MCP connection. Isolated per browser so multiple users stay separate.
Tokens are in-memory only — a backend restart requires re-login.
"""

import asyncio
import logging
import secrets
import time

from app.brightidea_oauth import Tokens, oauth
from app.mcp.brightidea_client import BrightIdeaConnection

logger = logging.getLogger(__name__)


class UserSession:
    def __init__(self, sid: str):
        self.sid = sid
        # Pending OAuth login attempts: state -> (code_verifier, origin).
        self.pending: dict[str, tuple[str, str | None]] = {}
        self.tokens: Tokens | None = None
        # Origin used for the active login, needed for token refresh (redirect_uri/client_id).
        self.oauth_origin: str | None = None
        self.connection: BrightIdeaConnection | None = None
        self._lock = asyncio.Lock()

    @property
    def logged_in(self) -> bool:
        return self.tokens is not None

    async def _ensure_valid_token(self) -> str:
        """Return a valid access token, refreshing if expired."""
        assert self.tokens is not None
        if self.tokens.expires_at and self.tokens.expires_at - time.time() < 60:
            if self.tokens.refresh_token:
                logger.info("Refreshing BrightIdea token for session")
                self.tokens = await oauth.refresh(self.tokens.refresh_token, self.oauth_origin)
                if self.connection:
                    await self.connection.close()
                    self.connection = None
        return self.tokens.access_token

    async def get_connection(self) -> BrightIdeaConnection | None:
        """Return a connected BrightIdea client, or None if not logged in."""
        if self.tokens is None:
            return None
        async with self._lock:
            token = await self._ensure_valid_token()
            if self.connection is None:
                conn = BrightIdeaConnection(token)
                try:
                    await conn.connect()
                except Exception as e:
                    logger.error("BrightIdea connect failed: %s", e)
                    return None
                self.connection = conn
            return self.connection

    async def set_tokens(self, tokens: Tokens, origin: str | None = None) -> None:
        async with self._lock:
            self.tokens = tokens
            self.oauth_origin = origin
            if self.connection:
                await self.connection.close()
                self.connection = None

    async def logout(self) -> None:
        async with self._lock:
            self.tokens = None
            self.pending.clear()
            if self.connection:
                await self.connection.close()
                self.connection = None


class UserSessionRegistry:
    def __init__(self):
        self._sessions: dict[str, UserSession] = {}
        self._lock = asyncio.Lock()

    async def get_or_create(self, sid: str) -> UserSession:
        async with self._lock:
            sess = self._sessions.get(sid)
            if sess is None:
                sess = UserSession(sid)
                self._sessions[sid] = sess
            return sess

    def get(self, sid: str | None) -> UserSession | None:
        if not sid:
            return None
        return self._sessions.get(sid)

    async def shutdown(self) -> None:
        for sess in list(self._sessions.values()):
            await sess.logout()
        self._sessions.clear()


registry = UserSessionRegistry()


def new_sid() -> str:
    return secrets.token_urlsafe(32)
