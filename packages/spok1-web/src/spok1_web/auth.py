"""Owner-only access (Tailscale identity header), security headers, CSRF tokens."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from spok1_web.config import Settings

LOCAL_CLIENTS = {"127.0.0.1", "::1"}
IDENTITY_HEADER = b"tailscale-user-login"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
)
SECURITY_HEADERS: list[tuple[bytes, bytes]] = [
    (b"content-security-policy", CSP.encode()),
    (b"referrer-policy", b"no-referrer"),
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]

FORBIDDEN_PAGE = (
    "<!doctype html><meta charset=utf-8><title>Not allowed</title>"
    '<body style="font:16px system-ui;margin:3rem"><h1>Not allowed</h1>'
    "<p>This page is private.</p></body>"
)


def is_allowed(settings: Settings, headers: dict[bytes, bytes], client_host: str | None) -> bool:
    login = headers.get(IDENTITY_HEADER, b"").decode("latin-1").strip().lower()
    if settings.owner and login and login == settings.owner.strip().lower():
        return True
    if not (settings.dev and client_host in LOCAL_CLIENTS):
        return False
    # dev mode trusts the local machine only: a request that went through a proxy is not local
    proxied = b"x-forwarded-for" in headers or any(k.startswith(b"tailscale-") for k in headers)
    return not proxied


class OwnerOnlyMiddleware:
    """Pure ASGI (no response buffering, so SSE streams straight through)."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope["headers"]}
        client = scope.get("client")
        host = client[0] if client else None

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                existing = {k.lower() for k, _ in message.get("headers", [])}
                extra = [(k, v) for k, v in SECURITY_HEADERS if k not in existing]
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        if not is_allowed(self.settings, headers, host):
            body = FORBIDDEN_PAGE.encode()
            await send_with_headers(
                {
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [
                        (b"content-type", b"text/html; charset=utf-8"),
                        (b"content-length", str(len(body)).encode()),
                        (b"cache-control", b"no-store"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send_with_headers)


class Csrf:
    """Stateless CSRF tokens: `nonce.signature`, signed with a per-process secret.

    H1 has no POST routes; H2 checks `verify()` on every state-changing request
    (token in the `X-CSRF-Token` header or a form field).
    """

    def __init__(self, secret: bytes | None = None) -> None:
        self._secret = secret or secrets.token_bytes(32)

    def _sign(self, nonce: str) -> str:
        return hmac.new(self._secret, nonce.encode(), hashlib.sha256).hexdigest()[:32]

    def token(self) -> str:
        nonce = secrets.token_hex(8)
        return f"{nonce}.{self._sign(nonce)}"

    def verify(self, token: str | None) -> bool:
        if not token or "." not in token:
            return False
        nonce, _, sig = token.partition(".")
        return hmac.compare_digest(sig, self._sign(nonce))
